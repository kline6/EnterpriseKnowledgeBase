import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { checkRelease } from './check_release_compliance.mjs'

// In-memory fixtures only. Never write approvals or modify the checkout.
const hash = s => createHash('sha256').update(s).digest('hex')
const tree = hash('synthetic unit-test tree')
function sample() {
  const state = ['isCE', 'isPE', 'isEE', 'isExpire'].map(k =>
    k + '(): boolean { return check(this.edition, this.license_is_valid) }').join('\n')
  const source = {
    LICENSE: readFileSync(new URL('../LICENSE', import.meta.url), 'utf8'),
    NOTICE: readFileSync(new URL('../NOTICE', import.meta.url), 'utf8'),
    'installer/requirements-silk.txt': readFileSync(new URL('../installer/requirements-silk.txt', import.meta.url), 'utf8'),
    'apps/common/edition.py': [
      "PRODUCT = 'Kline'", "EDITION = 'KLINE'", "BASELINE_EDITION = 'CE'", 'CAPABILITIES = ()',
      'def vendor_license_is_valid():', "    validator = get_model('license_is_valid')",
      '    if validator is None: return False', '    return callable(validator) and validator() is True',
    ].join('\n'),
    'apps/kline/settings/base/web.py': 'from common.edition import EDITION as edition\r\n',
    'apps/kline/settings/base/model.py': 'from common.edition import EDITION as edition, PRODUCT',
    'apps/common/database_model_manage/database_model_manage.py': 'return DatabaseModelManage.model_dict.get(model_name)',
    'apps/common/utils/common.py': [
      'def check_license_quota():', '    if not vendor_license_is_valid() and rows.count() >= limit:',
      '        raise ValidationError()', 'def valid_license():', '    def inner():', '        check_license_quota()',
    ].join('\n'),
    'apps/system_manage/serializers/system.py':
      "{'edition': EDITION, 'capabilities': list(CAPABILITIES), 'license_is_valid': vendor_license_is_valid()}",
    'apps/system_manage/serializers/valid_serializers.py': 'check_license_quota(model, valid_count)',
    'apps/application/serializers/application_access_token.py': 'if vendor_license_is_valid(): run()',
    'apps/chat/serializers/chat_authentication.py': 'if vendor_license_is_valid(): run()',
    'apps/chat/serializers/chat_embed_serializers.py': 'if vendor_license_is_valid(): run()',
    'ui/src/stores/modules/user.ts': [
      'license_is_valid: false,', "edition: 'CE',", state,
      "return this.edition === 'KLINE' && this.capabilities.includes(name)",
      'this.license_is_valid = ok.data.license_is_valid === true',
    ].join('\n'),
    'pyproject.toml': '[project]\ndependencies = [\n"pilk-nogil==0.4.3",\n"typing-extensions==4.16.0"\n]',
    '.dockerignore': 'apps/xpack/\n**/*.whl\ndocs/release/*\n!docs/release/THIRD_PARTY_NOTICES.txt',
  }
  const docs = {
    'sbom.cdx.json': JSON.stringify({ bomFormat: 'CycloneDX',
      components: [{ name: 'synthetic', version: '0', licenses: [{ license: { id: 'MIT' } }] },
        { name: 'pilk-nogil', version: '0.4.3', licenses: [{ license: { id: 'GPL-3.0-only' } }] },
        { name: 'typing_extensions', version: '4.16.0', licenses: [{ expression: 'PSF-2.0' }] }] }),
    'entitlement-tests.json': JSON.stringify({ sourceTreeSha256: tree,
      unlicensed: 'pass', expired: 'pass', independentFeatures: 'pass', commercialComponents: 'excluded' }),
    'rights.md': 'test-only rights record', 'source-delivery.md': 'test-only source record',
    'THIRD_PARTY_NOTICES.txt': 'test-only third-party notices',
  }
  const evidenceSha256 = {}
  for (const [name, text] of Object.entries(docs)) {
    evidenceSha256[name] = hash(text)
    source['docs/release/' + name] = text
  }
  source['docs/release/approval.json'] = JSON.stringify({ schemaVersion: 1, scope: 'kline-fork',
    approved: true, reviewer: 'unit-test-only', reviewedAt: '2025-01-01', sourceTreeSha256: tree, evidenceSha256 })
  return source
}

test('synthetic reviewed Kline fixture; ignore comments and normalize CRLF', () => {
  const files = sample()
  files['apps/kline/settings/base/web.py'] += "# edition = 'example'\r\n"
  assert.deepEqual(checkRelease(name => files[name], tree, true), [])
})

test('dirty tree, outdated review and missing evidence each block independently', () => {
  const files = sample()
  const read = name => files[name]
  assert.ok(checkRelease(read, tree, false).length)
  assert.ok(checkRelease(read, hash('other source'), true).length)
  delete files['docs/release/rights.md']
  assert.ok(checkRelease(read, tree, true).length)
})

test('an unrelated function cannot supply the quota checks', () => {
  const files = sample()
  const name = 'apps/common/utils/common.py'
  files[name] = 'def valid_license():\n    pass\n\ndef unrelated():\n    if not license_is_valid and rows.count():\n        raise ValidationError()'
  assert.ok(checkRelease(path => files[path], tree, true).some(msg => msg.includes(name)))
})

test('reject invalid approval dates', () => {
  const files = sample()
  const name = 'docs/release/approval.json'
  files[name] = files[name].replace('2025-01-01', '2025-02-31')
  assert.ok(checkRelease(path => files[path], tree, true).some(msg => msg.includes(name)))
})

test('malformed record, changed inventory and missing validation fail closed', () => {
  for (const name of ['docs/release/approval.json', 'docs/release/sbom.cdx.json',
    'apps/common/utils/common.py', 'ui/src/stores/modules/user.ts', 'NOTICE', 'LICENSE']) {
    const files = sample()
    files[name] = 'invalid'
    assert.ok(checkRelease(path => files[path], tree, true).length, name)
  }
})

test('same-name local modules are not evidence of vendor code; unreviewed native binaries block', () => {
  const files = sample()
  const local = ['apps/system_manage/models/xpack.py', 'apps/system_manage/views/xpack.py',
    'ui/src/views/application-overview/xpack-component/XPackLimitDrawer.vue']
  assert.deepEqual(checkRelease(path => files[path], tree, true, local), [])
  assert.ok(checkRelease(path => files[path], tree, true, [...local, 'apps/plugin.pyd']).length)
})

test('unresolved license metadata and unreviewed codec block even when file hashes match', () => {
  for (const [name, id] of [['synthetic', 'NOASSERTION'], ['pysilk', 'MIT']]) {
    const files = sample()
    const bom = 'docs/release/sbom.cdx.json'
    const review = 'docs/release/approval.json'
    const old = hash(files[bom])
    files[bom] = files[bom].replace('synthetic', name).replace('MIT', id)
    files[review] = files[review].replace(old, hash(files[bom]))
    assert.ok(checkRelease(path => files[path], tree, true).some(msg => msg.includes('CycloneDX')))
  }
})

test('incorrect identity, lost verification and missing packaging controls are rejected', () => {
  for (const name of ['apps/common/edition.py', 'apps/system_manage/serializers/system.py',
    'apps/application/serializers/application_access_token.py', 'apps/chat/serializers/chat_authentication.py',
    'apps/chat/serializers/chat_embed_serializers.py', '.dockerignore']) {
    const files = sample()
    files[name] = 'unreviewed'
    assert.ok(checkRelease(path => files[path], tree, true).length, name)
  }
})

test('product import is valid but edition reassignment is not', () => {
  const files = sample()
  const name = 'apps/kline/settings/base/model.py'
  files[name] += "\nedition = 'other'"
  assert.ok(checkRelease(path => files[path], tree, true).some(msg => msg.includes(name)))
})

test('unreviewed SILK versions, wheel digests, notices or mismatched SBOM are rejected', () => {
  for (const [path, change] of [
    ['pyproject.toml', '0.4.3'], ['installer/requirements-silk.txt', 'sha256:'],
    ['NOTICE', 'Skype Limited.'], ['docs/release/sbom.cdx.json', 'GPL-3.0-only'],
  ]) {
    const files = sample()
    const old = hash(files[path])
    files[path] = files[path].replace(change, 'incorrect')
    const review = 'docs/release/approval.json'
    files[review] = files[review].replace(old, hash(files[path]))
    assert.ok(checkRelease(name => files[name], tree, true).some(msg => msg.includes('SILK')), path)
  }
})

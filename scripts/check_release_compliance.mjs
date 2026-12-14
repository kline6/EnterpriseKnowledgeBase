// Offline preflight for the kline application image. No runtime imports or credentials.
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { lstatSync, readFileSync, realpathSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const script = fileURLToPath(import.meta.url)
const root = resolve(dirname(script), '..')
const evidenceDir = 'docs/release/'
const evidence = ['sbom.cdx.json', 'rights.md', 'entitlement-tests.json', 'source-delivery.md', 'THIRD_PARTY_NOTICES.txt']
const gpl = '8b1ba204bb69a0ade2bfcf65ef294a920f6bb361b317dba43c7ef29d96332b9b'
const sha = text => createHash('sha256').update(text).digest('hex')
const declared = value => typeof value === 'string' && value.trim().length > 0 &&
  !/^(?:NOASSERTION|NONE|UNKNOWN|UNLICENSED|N\/A|TBD)$/i.test(value.trim())
const parse = text => { try { return JSON.parse(text) } catch { return null } }

// These are regression checks for the Kline fork's reviewed vendor boundary, not a license verifier.
// Changes to the implementation or a different edition need an explicit policy review.
export function checkRelease(read, sourceDigest, clean, tracked = []) {
  const failures = new Set()
  const block = message => failures.add(message)
  const get = name => {
    try {
      const text = read(name).replace(/\r\n/g, '\n')
      if (text.trim()) return text
    } catch { /* Report only the path; never print file contents. */ }
    block('Missing or unreadable: ' + name)
    return ''
  }
  const requireMatch = (path, patterns, comment = /^\s*#.*/gm) => {
    const code = get(path).replace(comment, '')
    if (!patterns.every(re => re.test(code))) block('Review edition/entitlement checks: ' + path)
    return code
  }
  if (!clean) block('Release requires a clean, tracked source and review snapshot.')
  if (sha(get('LICENSE')) !== gpl) block('Verify the complete GPLv3 license text.')
  const notice = get('NOTICE')
  if (!/Kline/i.test(notice) || !/\d{4}-\d\d-\d\d/.test(notice)) {
    block('Verify product name and modification date in NOTICE.')
  }
  // Local features are not vendor claims. Neither filenames such as xpack.py
  // nor differences from the project tree establish third-party ownership.
  const identity = 'apps/common/edition.py'
  const policy = requireMatch(identity, [
    /^PRODUCT\s*=\s*['"]Kline['"]/m, /^EDITION\s*=\s*['"]KLINE['"]/m,
    /^BASELINE_EDITION\s*=\s*['"]CE['"]/m, /^CAPABILITIES\s*=/m,
    /get_model\(['"]license_is_valid['"]\)/, /callable\(validator\)\s+and\s+validator\(\)\s+is\s+True/,
    /\breturn False\b/,
  ])
  if (/^\s*return\s+True\b/m.test(policy.split('def vendor_license_is_valid(')[1]?.split(/^def /m)[0] || '')) {
    block('Review vendor verification: ' + identity)
  }
  for (const service of ['web', 'model']) {
    const file = 'apps/kline/settings/base/' + service + '.py'
    const code = requireMatch(file, [/^from common\.edition import EDITION as edition(?:,\s*PRODUCT)?\s*$/m])
    if (/^edition\s*=/m.test(code)) block('Review product identity override: ' + file)
  }
  requireMatch('apps/system_manage/serializers/system.py', [
    /['"]edition['"]:\s*EDITION\b/, /['"]capabilities['"]:\s*list\(CAPABILITIES\)/,
    /['"]license_is_valid['"]:\s*vendor_license_is_valid\(\)/,
  ])
  const registry = 'apps/common/database_model_manage/database_model_manage.py'
  const lookup = requireMatch(registry, [/return\s+DatabaseModelManage\.model_dict\.get\(model_name\)/])
  if (/lambda\s*:\s*True\b/.test(lookup)) block('Review entitlement fallback: ' + registry)

  const common = 'apps/common/utils/common.py'
  const utilities = get(common).replace(/^[ \t]*#.*/gm, '')
  const quota = utilities.split('def check_license_quota(')[1]?.split(/^(?:def|class) /m)[0] || ''
  const decorator = utilities.split('def valid_license(')[1]?.split(/^(?:def|class) /m)[0] || ''
  if (!/vendor_license_is_valid\(\)/.test(quota) || !/\.count\(/.test(quota) || !/\braise\s+/.test(quota) ||
      !/\bcheck_license_quota\(/.test(decorator)) block('Review quota validation: ' + common)
  requireMatch('apps/system_manage/serializers/valid_serializers.py', [/\bcheck_license_quota\(/, /\bvalid_count\b/])
  for (const file of ['apps/application/serializers/application_access_token.py',
    'apps/chat/serializers/chat_authentication.py', 'apps/chat/serializers/chat_embed_serializers.py']) {
    const code = requireMatch(file, [/\bvendor_license_is_valid\(\)/])
    if (/\blicense_is_valid\s*=\s*True\b/.test(code)) block('Review vendor status: ' + file)
  }
  const store = 'ui/src/stores/modules/user.ts'
  const app = requireMatch(store, [
    /^\s*license_is_valid:\s*false\s*,/m, /^\s*edition:\s*['"](?:CE|KLINE)['"]\s*,/m,
    /this\.edition\s*===\s*['"]KLINE['"]/, /this\.capabilities\.includes\(/,
    /this\.license_is_valid\s*=\s*ok\.data\.license_is_valid\s*===\s*true/,
  ], /^\s*\/\/.*/gm)
  for (const name of ['isCE', 'isPE', 'isEE', 'isExpire']) {
    const action = app.split(new RegExp('\\b' + name + '\\(\\)\\s*(?::\\s*boolean\\s*)?\\{'))[1]?.split('}')[0] || ''
    if (!action.includes('this.edition') || (name !== 'isCE' && !action.includes('this.license_is_valid'))) {
      block('Review UI edition state: ' + store)
    }
  }
  const manifest = get('pyproject.toml')
  if (/^\s*['"]pysilk\b/im.test(manifest) || /\b(?:from|import)\s+pysilk\b/.test(utilities)) {
    block('Unverified SILK runtime dependency.')
  }
  // Pin only the reviewed codec subset, not the application or Git HEAD.
  const codecLock = get('installer/requirements-silk.txt').replace(/^#.*$/gm, '').trim().replace(/\s+/g, ' ')
  if (!/^\s*['"]pilk-nogil==0\.4\.3['"],?\s*$/m.test(manifest) ||
      !/^\s*['"]typing-extensions==4\.16\.0['"],?\s*$/m.test(manifest) ||
      sha(codecLock) !== '9d8964f8ffee77efd1496353fdae0b4dd9f4a3c1e2f462e634dc73006b97ed56') {
    block('Review the SILK runtime versions and platform wheel hashes.')
  }
  if (!notice.includes('pilk-nogil 0.4.3') || !notice.includes('typing_extensions 4.16.0') ||
      !notice.includes('Copyright (c) 2006-2012, Skype Limited.') ||
      !notice.includes("NO EXPRESS OR IMPLIED LICENSES TO ANY PARTY'S PATENT RIGHTS")) {
    block('Missing SILK attribution or patent notice.')
  }
  const context = get('.dockerignore').split('\n').map(line => line.trim())
  for (const rule of ['apps/xpack/', '**/*.whl', 'docs/release/*', '!docs/release/THIRD_PARTY_NOTICES.txt']) {
    if (!context.includes(rule)) block('Review external component / notice packaging: ' + rule)
  }
  // A packaged binary needs explicit review; local source files sharing a
  // feature name with a vendor product are not a reason to reject a build.
  for (const name of tracked) {
    if (/^(?:apps|installer|ui\/(?:src|public))\//i.test(name) &&
        !/^apps\/(?:static|xpack)\//i.test(name) &&
        /\.(?:pyd|dll|so(?:\.\d+)*|dylib|egg|jar|war|exe|onnx|pt|safetensors)$/i.test(name)) {
      block('Unreviewed bundled runtime binary; verify provenance before extending release policy: ' + name)
    }
  }
  // The review must apply to this source tree, not an earlier reviewed build.
  const record = parse(get(evidenceDir + 'approval.json'))
  if (!record || record.schemaVersion !== 1 || record.scope !== 'kline-fork' ||
      record.approved !== true || typeof record.reviewer !== 'string' || !record.reviewer.trim() ||
      !/^\d{4}-\d\d-\d\d$/.test(record.reviewedAt) ||
      !Number.isFinite(Date.parse(record.reviewedAt)) || Date.parse(record.reviewedAt) > Date.now() ||
      new Date(record.reviewedAt).toISOString().slice(0, 10) !== record.reviewedAt ||
      !/^[0-9a-f]{64}$/.test(sourceDigest) || record.sourceTreeSha256 !== sourceDigest) {
    block('Missing, invalid or outdated Kline release review in docs/release/approval.json.')
  }
  if (record) {
    for (const file of evidence) {
      const text = get(evidenceDir + file)
      if (record.evidenceSha256?.[file] !== sha(text)) block('Review evidence digest mismatch: ' + file)
      if (file === 'sbom.cdx.json') {
        const bom = parse(text)
        if (bom?.bomFormat !== 'CycloneDX' || !Array.isArray(bom.components) || !bom.components.length ||
            bom.components.some(c => !declared(c?.name) || !declared(c.version) || /^pysilk$/i.test(c.name) || !Array.isArray(c.licenses) ||
              !c.licenses.some(l => declared(l?.expression) || declared(l?.license?.id) || declared(l?.license?.name)))) {
          block('Missing component evidence or unverified runtime in the reviewed CycloneDX inventory.')
        } else {
          for (const [name, version, license] of [['pilk-nogil', '0.4.3', /^GPL-3\.0(?:-only)?$/],
            ['typing-extensions', '4.16.0', /^PSF-2\.0$/]]) {
            const entries = bom.components.filter(c => c.name.toLowerCase().replace(/_/g, '-') === name)
            if (!entries.length || entries.some(c => c.version !== version ||
                !c.licenses.some(l => license.test(l?.expression || l?.license?.id)))) {
              block('Missing or conflicting reviewed SILK dependency in CycloneDX: ' + name)
            }
          }
        }
      }
      if (file === 'entitlement-tests.json') {
        const tests = parse(text)
        if (tests?.sourceTreeSha256 !== sourceDigest || tests?.unlicensed !== 'pass' ||
            tests?.expired !== 'pass' || tests?.independentFeatures !== 'pass' || tests?.commercialComponents !== 'excluded') {
          block('Missing checkout-specific evidence for local features, vendor checks and excluded commercial components.')
        }
      }
    }
  }
  return [...failures]
}

if (process.argv[1] && process.argv[1] !== '-' && realpathSync(process.argv[1]) === realpathSync(script)) {
  try {
    const git = (...args) => execFileSync('git', ['--no-optional-locks', ...args],
      { cwd: root, stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 32 * 1024 * 1024 })
    const entries = git('ls-tree', '-rz', 'HEAD').toString('utf8').split('\0').filter(Boolean)
    const filename = entry => entry.slice(entry.indexOf('\t') + 1)
    const tracked = new Set(entries.map(filename))
    const digest = sha(entries.filter(entry => !filename(entry).startsWith(evidenceDir)).join('\0') + '\0')
    const clean = git('status', '--porcelain=v1', '-z', '--untracked-files=normal').length === 0
    const read = name => {
      const file = join(root, name)
      if (name.startsWith(evidenceDir) && !tracked.has(name)) throw new Error()
      if (realpathSync(file) !== join(realpathSync(root), name) || !lstatSync(file).isFile()) throw new Error()
      return readFileSync(file, 'utf8')
    }
    const failures = checkRelease(read, digest, clean, tracked)
    console.log('Source tree identifier (HEAD, excludes docs/release/):', digest)
    for (const failure of failures) console.error('BLOCKED:', failure)
    if (failures.length) process.exitCode = 1
    else console.log('Static preflight passed. Human approval and final artifact verification remain required.')
  } catch {
    console.error('BLOCKED: cannot verify checkout or release evidence.')
    process.exitCode = 1
  }
}

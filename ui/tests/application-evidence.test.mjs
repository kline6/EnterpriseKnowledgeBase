// Compile the real dialog and exercise its payload without any server or model.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'
import thresholds from './search-threshold-fixture.mjs'

const filename = 'src/views/application/component/ParamSettingDialog.vue'
const { descriptor, errors } = parse(readFileSync(filename, 'utf8'), { filename })
assert.deepEqual(errors, [])
const id = 'evidence'
assert.deepEqual(compileTemplate({ source: descriptor.template.content, id, filename }).errors, [])
const { code } = await transformWithEsbuild(compileScript(descriptor, { id }).content,
  'fixture.ts', { format: 'cjs', target: 'es2022' })
const modules = {
  vue,
  '@/utils/search-threshold': thresholds,
  '@/locales': { t: key => key },
  '@/utils/application': { isWorkFlow: type => type === 'WORK_FLOW' },
  lodash: { cloneDeep: data => JSON.parse(JSON.stringify(data)) },
}
const module = { exports: {} }
new Function('module', 'exports', 'require', code)(module, module.exports, key => modules[key])
const api = module.exports.default

async function save(settings, edit, type) {
  let result
  const dialog = api.setup({}, { expose() {}, emit: (name, data) => {
    assert.equal(name, 'refresh')
    result = data.knowledge_setting
  } })
  dialog.open({ knowledge_setting: settings }, type)
  edit?.(dialog)
  await dialog.submit({ validate: fn => fn(true) })
  return vue.toRaw(result)
}

test('evidence is opt-in, round-trips and leaves the original settings intact', async () => {
  const base = { top_n: 4, no_references_setting: { status: 'designated_answer', value: 'No evidence' } }
  assert.deepEqual(await save(base), base)
  const on = await save(base, dialog => { dialog.anchoredEvidence.value = true })
  assert.equal(base.evidence_policy, undefined)
  assert.deepEqual(on, { ...base, evidence_policy: 'anchored' })
  assert.deepEqual(await save(on), on)
  assert.deepEqual(await save(on, dialog => { dialog.anchoredEvidence.value = false }), base)
  const ai = await save(on, dialog => {
    dialog.form.value.knowledge_setting.no_references_setting.status = 'ai_questioning'
  })
  assert.equal(ai.evidence_policy, undefined)
  assert.equal(ai.no_references_setting.status, 'ai_questioning')
})

test('workflow retrieval continues without simple-app options', async () => {
  const base = { top_n: 4, search_mode: 'blend' }
  assert.deepEqual(await save(base, null, 'WORK_FLOW'), base)
})

test('switching back to hybrid preserves the configured cutoff without leaking other modes', async () => {
  const base = {
    search_mode: 'blend',
    similarity: 0.55,
    top_n: 2,
    no_references_setting: { status: 'designated_answer', value: 'No evidence' },
  }
  const restored = await save(base, dialog => {
    dialog.changeHandle('keywords')
    assert.equal(dialog.form.value.knowledge_setting.similarity, 0)
    dialog.changeHandle('blend')
  })
  assert.deepEqual(restored, base)
  const workflow = await save({ search_mode: 'embedding', similarity: 0.58 }, dialog => {
    dialog.changeHandle('blend')
  }, 'WORK_FLOW')
  assert.deepEqual(workflow, { search_mode: 'blend', similarity: 0.58 })
})

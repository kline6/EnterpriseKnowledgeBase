// Real Vue setup with a deferred transport. No HTTP calls or model dependencies.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as vue from 'vue'
import lodash from 'lodash'
import { parse, compileScript, compileTemplate } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'
import thresholds from './search-threshold-fixture.mjs'

const filename = 'src/views/hit-test/index.vue'
const { descriptor, errors } = parse(readFileSync(filename, 'utf8'), { filename })
assert.deepEqual(errors, [])
const script = compileScript(descriptor, { id: 'hit-test' })
const template = compileTemplate({
  source: descriptor.template.content,
  id: 'hit-test',
  filename,
  compilerOptions: { bindingMetadata: script.bindings },
})
assert.deepEqual(template.errors, [])
const { code } = await transformWithEsbuild(script.content, 'hit-test.ts', {
  format: 'cjs',
  target: 'es2022',
})

function setup() {
  const pending = []
  const service = {
    putKnowledgeHitTest(id, params, loading) {
      assert.equal(id, 'training')
      loading.value = true
      return new Promise((resolve, reject) => pending.push({ params, resolve, reject })).finally(
        () => {
          loading.value = false
        },
      )
    },
  }
  const modules = {
    vue,
    '@/utils/search-threshold': thresholds,
    'vue-router': { useRoute: () => ({ path: '/knowledge/training', params: { id: 'training' } }) },
    '@/stores': () => ({}),
    '@/utils/dynamics-api/shared-api': { loadSharedApi: () => service },
    lodash,
  }
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', code)(mod, mod.exports, (id) => modules[id] ?? {})
  const state = mod.exports.default.setup({}, { expose() {} })
  const send = (text, event = {}) => {
    state.inputValue.value = text
    state.sendChatHandle({ preventDefault() {}, ...event })
  }
  return { state, pending, send }
}
const flush = () => new Promise((resolve) => setImmediate(resolve))

test('hybrid hit test keeps the server rank and the original scores, even after refresh', async () => {
  const { state, pending, send } = setup()
  state.settingChange('open')
  state.changeHandle('blend')
  state.cloneForm.value.top_number = 2
  state.cloneForm.value.similarity = 0.55
  state.settingChange('close')
  send('HEVC 批准')
  assert.deepEqual(pending[0].params, {
    query_text: 'HEVC 批准',
    search_mode: 'blend',
    similarity: 0.55,
    top_number: 2,
  })
  const rows = [
    { id: 'H.265 approval', comprehensive_score: 0.69, similarity: 0.65 },
    { id: 'HEVC other', comprehensive_score: 0.92, similarity: 0.91 },
  ]
  for (let n = 0; n < 2; n++) {
    if (n) state.refresh()
    pending[n].resolve({ data: structuredClone(rows) })
    await flush()
    assert.deepEqual(state.paragraphDetail.value, rows)
  }
})

test('hit-test mode switches retain custom thresholds and cancel never changes saved settings', () => {
  const { state } = setup()
  state.formInline.value.similarity = 0.55
  state.settingChange('open')
  state.changeHandle('blend')
  assert.equal(state.cloneForm.value.similarity, 0.55)
  state.cloneForm.value.similarity = 1.25
  state.changeHandle('keywords')
  assert.equal(state.cloneForm.value.similarity, 0)
  state.changeHandle('embedding')
  assert.equal(state.cloneForm.value.similarity, 0.55)
  state.changeHandle('blend')
  assert.equal(state.cloneForm.value.similarity, 1.25)
  state.popoverVisible.value = false
  state.settingChange('open')
  assert.equal(state.cloneForm.value.search_mode, 'embedding')
  state.changeHandle('blend')
  assert.equal(state.cloneForm.value.similarity, 0.55)
})

test('slow results keep their original heading and leave the next question intact', async () => {
  const { state, pending, send } = setup()
  send('distance')
  send('radius')
  assert.equal(pending.length, 1)
  assert.equal(pending[0].params.query_text, 'distance')
  pending[0].resolve({ data: [{ id: 'moon', content: '384400' }] })
  await flush()
  assert.equal(state.questionTitle.value, 'distance')
  assert.equal(state.inputValue.value, 'radius')
  assert.equal(state.paragraphDetail.value[0].content, '384400')
  state.refresh()
  assert.equal(pending[1].params.query_text, 'distance')
  pending[1].resolve({ data: [] })
  await flush()
  assert.equal(state.inputValue.value, 'radius')
  assert.equal(state.paragraphDetail.value.length, 0)
})

test('composition and whitespace do not submit; a failed query can be retried', async () => {
  const { state, pending, send } = setup()
  send('    ')
  send('composition', { isComposing: true })
  assert.equal(pending.length, 0)
  send('radius')
  pending[0].reject(new Error('temporary transport failure'))
  await flush()
  assert.equal(state.searchFailed.value, true)
  assert.equal(state.loading.value, false)
  assert.equal(state.inputValue.value, 'radius')
  send('radius')
  pending[1].resolve({ data: null })
  await flush()
  assert.equal(state.searchFailed.value, false)
  assert.equal(state.inputValue.value, '')
  assert.deepEqual(state.paragraphDetail.value, [])
  assert.equal(state.first.value, false)
})

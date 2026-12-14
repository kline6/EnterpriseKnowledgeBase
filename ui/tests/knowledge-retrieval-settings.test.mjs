// Mount the actual settings and base form. Only the model picker and transport are local fixtures.
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { readFileSync } from 'node:fs'
import { JSDOM } from 'jsdom'
import lodash from 'lodash'
import thresholds from './search-threshold-fixture.mjs'

const dom = new JSDOM('<div id="app"></div>', { pretendToBeVisual: true })
for (const key of [
  'window',
  'document',
  'Node',
  'Element',
  'SVGElement',
  'HTMLElement',
  'HTMLInputElement',
  'HTMLTextAreaElement',
  'MutationObserver',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
  'navigator',
  'Event',
  'MouseEvent',
  'CustomEvent',
  'FocusEvent',
  'KeyboardEvent',
]) {
  Object.defineProperty(globalThis, key, { configurable: true, value: dom.window[key] })
}
globalThis.ResizeObserver = window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}
after(() => dom.window.close())

const vue = await import('vue')
const { parse, compileScript } = await import('vue/compiler-sfc')
const { transformWithEsbuild } = await import('vite')
const { default: ElementPlus } = await import('element-plus')
const { createI18n } = await import('vue-i18n')
const flush = async () => {
  await new Promise((resolve) => setImmediate(resolve))
  await vue.nextTick()
}
const get = (selector) => document.querySelector(selector)
const fields = () => [...document.querySelectorAll('.retrieval-settings textarea')]
const click = async (selector) => {
  get(selector).click()
  await flush()
}
const save = () => click('.text-right button')
const add = () => click('.retrieval-settings button:not(.is-link)')
const toggle = () => click('.retrieval-settings input[type=checkbox]')
async function input(field, value) {
  field.value = value
  field.dispatchEvent(new Event('input', { bubbles: true }))
  await flush()
}

async function load(file, mocks = {}) {
  let source = readFileSync(file, 'utf8')
  if (file.endsWith('.vue')) {
    const { descriptor, errors } = parse(source, { filename: file })
    assert.deepEqual(errors, [])
    source = compileScript(descriptor, { id: 'glossary', inlineTemplate: true }).content
  }
  const { code } = await transformWithEsbuild(source, 'glossary.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', code)(mod, mod.exports, (id) => {
    if (id.startsWith('@/assets/')) return ''
    assert.ok(Object.hasOwn(mocks, id), 'Unexpected import: ' + id)
    return mocks[id]
  })
  return mod.exports
}
const root = 'src/views/knowledge/'
const settings = await load(root + 'retrieval-settings.ts')
const messages = {}
for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
  const knowledge = (await load('src/locales/lang/' + locale + '/views/knowledge.ts')).default
  messages[locale] = { views: { knowledge } }
}
const base = {
  id: 'grain',
  name: '粮食产量',
  desc: '统计公告',
  embedding_model_id: 'original',
  type: 0,
  file_count_limit: 45,
  file_size_limit: 75,
  meta: { kept: { note: 'unrelated' } },
}
const pair = { entity: ['秋粮', 'autumn grain'], topic: ['产量', 'production'] }
const copy = (x) => JSON.parse(JSON.stringify(x))

async function mountDialog(ctx, file) {
  const t = (key) => key
  const component = await load(file, {
    vue,
    lodash,
    '@/utils/search-threshold': thresholds,
    '@/utils/application': { isWorkFlow: (type) => type === 'WORK_FLOW' },
    '@/locales': { t },
  })
  const saved = []
  const app = vue.createApp(component.default, { onRefresh: (data) => saved.push(copy(data)) })
  app.config.globalProperties.$t = t
  app.use(ElementPlus)
  app.component('AppIcon', () => null)
  const page = app.mount('#app')
  ctx.after(() => app.unmount())
  return { page, saved }
}

test('real workflow retrieval radios preserve the chosen threshold and store the selected mode', async (ctx) => {
  const { page, saved } = await mountDialog(
    ctx,
    'src/views/application/component/ParamSettingDialog.vue',
  )
  const config = {
    similarity: 0.55,
    search_mode: 'embedding',
    top_n: 3,
    max_paragraph_char_number: 5000,
  }
  page.open({ knowledge_setting: config }, 'WORK_FLOW')
  await flush()
  await click('.el-dialog input[type=radio][value=keywords]')
  assert.equal(Number(get('.el-dialog input[role=spinbutton]').value), 0)
  await click('.el-dialog input[type=radio][value=blend]')
  assert.equal(Number(get('.el-dialog input[role=spinbutton]').value), 0.55)
  await click('.el-dialog__footer .el-button--primary')
  assert.deepEqual(saved[0].knowledge_setting, { ...config, search_mode: 'blend' })
  assert.equal(config.search_mode, 'embedding')
})

test('reranker count is an integer while a fractional score threshold survives saving', async (ctx) => {
  const { page, saved } = await mountDialog(
    ctx,
    'src/workflow/nodes/reranker-node/ParamSettingDialog.vue',
  )
  page.open({ similarity: 0.543, top_n: 2, max_paragraph_char_number: 5000 })
  await flush()
  const count = document.querySelectorAll('.el-dialog input[role=spinbutton]')[1]
  await input(count, '3.6')
  count.dispatchEvent(new Event('change', { bubbles: true }))
  await flush()
  await click('.el-dialog__footer .el-button--primary')
  assert.equal(saved[0].top_n, 4)
  assert.equal(saved[0].similarity, 0.543)
})

async function mount(ctx, data, editable = true) {
  const calls = []
  let stored = copy(data)
  let approved = false
  const api = {
    async getKnowledgeDetail(id) {
      assert.equal(id, 'grain')
      return { data: copy(stored) }
    },
    async getSelectModelList() {
      return { data: [] }
    },
    async putKnowledge(id, payload) {
      assert.equal(id, 'grain')
      calls.push(copy(payload))
      stored = { ...stored, ...copy(payload) }
    },
    async putReEmbeddingKnowledge() {
      calls.push('rebuild')
    },
  }
  const i18n = createI18n({
    legacy: false,
    locale: 'zh-CN',
    messages,
    missingWarn: false,
    fallbackWarn: false,
  })
  const mocks = {
    vue,
    lodash,
    './retrieval-settings': settings,
    'vue-router': { useRoute: () => ({ path: '/knowledge/grain', params: { id: 'grain' } }) },
    '@/permission': { knowledge: { workspace: { edit: () => editable } } },
    '@/locales': { t: i18n.global.t },
    '@/utils/dynamics-api/shared-api': { loadSharedApi: () => api },
    '@/utils/message': {
      MsgSuccess() {},
      async MsgConfirm() {
        if (!approved) throw new Error('cancel')
        return 'confirm'
      },
    },
  }
  mocks['@/views/knowledge/component/BaseForm.vue'] = (
    await load(root + 'component/BaseForm.vue', mocks)
  ).default
  const app = vue.createApp((await load(root + 'KnowledgeSetting.vue', mocks)).default)
  app.use(ElementPlus)
  app.use(i18n)
  app.component('AppIcon', () => null)
  app.component('ModelSelect', (props) =>
    vue.h('button', {
      type: 'button',
      id: 'change-model',
      onClick: () => props['onUpdate:modelValue']('new'),
    }),
  )
  app.mount('#app')
  let mounted = true
  const close = () => {
    if (mounted) app.unmount()
    mounted = false
  }
  ctx.after(close)
  await flush()
  return { calls, read: () => copy(stored), close, approve: () => (approved = true) }
}

test('terms and compound setting round-trip, clear and preserve unrelated metadata without re-indexing', async (ctx) => {
  const page = await mount(ctx, base)
  await save()
  assert.ok(!('meta' in page.calls[0]))
  await add()
  await save()
  assert.match(get('[role=alert]').textContent, /第 1 组.*对象.*1–6/)
  await input(fields()[0], '秋粮\nautumn grain')
  await input(fields()[1], '产量\n产量')
  await save()
  assert.match(get('[role=alert]').textContent, /主题.*重复/)
  assert.equal(page.calls.length, 1)
  await input(fields()[1], '产量\nproduction')
  await toggle()
  await save()
  assert.deepEqual(page.calls[1], {
    ...lodash.omit(base, ['id', 'type', 'meta']),
    meta: { ...base.meta, retrieval_aliases_v1: [pair], retrieval_compound_v1: true },
  })
  assert.equal(page.calls.length, 2)
  assert.equal(get('[role=alert]'), null)
  page.close()
  const next = await mount(ctx, page.read())
  assert.deepEqual(
    fields().map((el) => el.value),
    ['秋粮\nautumn grain', '产量\nproduction'],
  )
  assert.equal(get('.retrieval-settings input').checked, true)
  await click('.retrieval-settings .is-link')
  await toggle()
  await save()
  assert.deepEqual(next.read().meta, {
    ...base.meta,
    retrieval_aliases_v1: [],
    retrieval_compound_v1: false,
  })
  await save()
  assert.ok(!('meta' in next.calls[1]))
})

test('web settings keep source, selector and other options when only glossary changes', async (ctx) => {
  const meta = { source_url: 'https://example.invalid', selector: 'article', note: 'untouched' }
  const page = await mount(ctx, { ...base, type: 1, meta })
  await add()
  await input(fields()[0], '秋粮\nautumn grain')
  await input(fields()[1], '产量\nproduction')
  await save()
  assert.deepEqual(page.read().meta, { ...meta, retrieval_aliases_v1: [pair] })
  await click('.retrieval-settings .is-link')
  await save()
  assert.deepEqual(page.read().meta, meta)
})

test('read-only settings cannot add, delete, type, enable or save', async (ctx) => {
  await mount(ctx, { ...base, meta: { retrieval_aliases_v1: [pair] } }, false)
  assert.equal(fields().length, 2)
  assert.ok(fields().every((el) => el.readOnly))
  assert.ok(get('.retrieval-settings input').disabled)
  assert.equal(get('.retrieval-settings button, .text-right button'), null)
})

test('an unsupported imported glossary is not silently replaced on ordinary save', async (ctx) => {
  const meta = { retrieval_aliases_v1: [{ ...pair, future: true }] }
  const page = await mount(ctx, { ...base, meta })
  assert.equal(fields().length, 0)
  assert.match(get('.retrieval-settings').textContent, /已保留/)
  await save()
  assert.ok(!('meta' in page.calls[0]))
  assert.deepEqual(page.read().meta, meta)
})

test('an embedding change still needs confirmation, then rebuilds exactly once', async (ctx) => {
  const page = await mount(ctx, base)
  await click('#change-model')
  await save()
  assert.deepEqual(page.calls, [])
  page.approve()
  await save()
  await toggle()
  await save()
  assert.equal(page.calls[0].embedding_model_id, 'new')
  assert.equal(page.calls[1], 'rebuild')
  assert.equal(page.calls[2].meta.retrieval_compound_v1, true)
  assert.equal(page.calls.length, 3)
})

test('literal aliases enforce the backend bounds, case, whitespace, Unicode and unique mappings', () => {
  const parse = (...pairs) => settings.prepareRetrieval({ pairs, compound: false }, {})
  const term = (entity, topic = '产量\nproduction') => ({ entity, topic })
  for (const text of [
    'a',
    '秋粮 ',
    ' 秋粮',
    'au  tumn',
    '🌾🌾',
    'ab\tcd',
    'ab\u200b',
    'x'.repeat(65),
  ]) {
    assert.equal(parse(term(text)).error.reason, 'spelling')
  }
  assert.equal(parse(term('秋粮\n秋粮')).error.reason, 'duplicate')
  assert.equal(parse(term('秋粮\nAU'), term('夏粮\nAU')).error.reason, 'conflict')
  assert.equal(parse(term('秋粮\n产量')).error.reason, 'conflict')
  assert.equal(parse(term('aa\nbb\ncc\ndd\nee\nff\ngg')).error.reason, 'count')
  assert.equal(
    parse(...Array.from({ length: 33 }, (_, i) => term('秋粮' + i))).error.reason,
    'limit',
  )
  assert.equal(
    parse(...Array.from({ length: 32 }, (_, i) => term('秋粮' + i))).meta.retrieval_aliases_v1
      .length,
    32,
  )
  for (const text of [
    'H.265\nHEVC\nhevc',
    '秋粮\nAutumn grain',
    '𠀀'.repeat(64),
    'aa\nbb\ncc\ndd\nee\nff',
  ]) {
    const meta = parse(term(text)).meta
    assert.deepEqual(settings.readRetrieval(meta).pairs, [term(text)])
  }
  assert.equal(settings.readRetrieval({ retrieval_compound_v1: 1 }), null)
  for (const { views } of Object.values(messages)) {
    assert.deepEqual(
      Object.keys(views.knowledge.retrieval),
      Object.keys(messages['zh-CN'].views.knowledge.retrieval),
    )
  }
})

// Exercise dashboard component setup and styles without a user session or live services.
import { readFileSync, existsSync } from 'node:fs'
import assert from 'node:assert/strict'
import test from 'node:test'
import * as vue from 'vue'
import { compileScript, compileStyleAsync, compileTemplate, parse } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'

const home = new URL('../src/views/home/', import.meta.url)
const source = (name) =>
  readFileSync(new URL((name === 'index' ? '' : 'component/') + name + '.vue', home), 'utf8')
const sfc = (name) => {
  const filename = name + '.vue'
  const { descriptor, errors } = parse(source(name), { filename })
  assert.deepEqual(errors, [])
  return descriptor
}

async function component(name, modules = {}) {
  const descriptor = sfc(name)
  const hooks = []
  const input = compileScript(descriptor, { id: 'dashboard-test' })
  const { code } = await transformWithEsbuild(input.content, name + '.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const defaults = {
    vue: {
      ...vue,
      onMounted(fn) {
        hooks.push(fn)
      },
    },
    'vue-router': { useRouter: () => ({}) },
    '@/locales': { t: (key) => key },
    '@/stores': () => ({ user: { getWorkspaceId: () => 'workspace-a' } }),
    '@/utils/time': { nowDate: '2026-05-15', beforeDay: (n) => 'before-' + n },
    '@/utils/common': { toThousands: String, numberFormat: String },
    '@/utils/array': { getAttrsArray: (rows, key) => rows.map((r) => r[key]) },
  }
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', code)(
    mod,
    mod.exports,
    (id) => modules[id] ?? defaults[id] ?? {},
  )
  const state = mod.exports.default.setup({}, { expose() {} })
  return { state, mount: () => Promise.all(hooks.map((fn) => fn())) }
}

test('all dashboard scripts, templates and scoped styles compile; mountain is decorative', async () => {
  for (const name of [
    'index',
    'QuickCreate',
    'ResourceAggregation',
    'StatisticsCharts',
    'Ranking',
    'RankingDrawer',
  ]) {
    const descriptor = sfc(name)
    const compiled = compileScript(descriptor, { id: 'dashboard-test' })
    const { errors } = compileTemplate({
      filename: name + '.vue',
      source: descriptor.template.content,
      id: 'dashboard-test',
      compilerOptions: { bindingMetadata: compiled.bindings },
    })
    assert.deepEqual(errors, [])
    for (const style of descriptor.styles) {
      assert.ok(style.scoped)
      const css = await compileStyleAsync({
        filename: name + '.vue',
        id: 'data-v-dashboard-test',
        source: style.content,
        scoped: true,
        preprocessLang: style.lang,
      })
      assert.deepEqual(css.errors, [])
      if (name === 'index') assert.match(css.code, /\.home-section-title::before/)
    }
  }
  assert.ok(existsSync(new URL('../../assets/kline-reference/mountain-sun.svg', home)))
  assert.match(source('index'), /mountain-sun\.svg[^>]+alt=""/)
  assert.match(source('index'), /theme\.themeInfo\?\.slogan/)
})

test('quick actions follow workspace permissions and keep distinct dialog entry points', async () => {
  const access = vue.reactive({ application: false, knowledge: true, tool: false, model: false })
  const permissions = Object.fromEntries(
    Object.keys(access).map((key) => [key, { workspace: { create: () => access[key] } }]),
  )
  const { state } = await component('QuickCreate', { '@/permission': permissions })
  assert.deepEqual(state.canCreate.value, { ...access })
  assert.equal((source('QuickCreate').match(/class="quick-create-card"/g) || []).length, 4)
  for (const key of Object.keys(access))
    assert.ok(source('QuickCreate').includes('v-if="canCreate.' + key + '"'))
  const actions = []
  state.CreateKnowledgeDialogRef.value = { open: (args) => actions.push(args.id) }
  state.openCreateKnowledgeDialog({})
  await vue.nextTick()
  access.application = true
  assert.equal(state.canCreate.value.application, true)
  state.CreateApplicationDialogRef.value = {
    open: (workspace, mode) => actions.push(workspace + ':' + mode),
  }
  state.openCreateApplicationDialog('SIMPLE')
  state.openCreateApplicationDialog('WORK_FLOW')
  state.ToolFormDrawerRef.value = { open: () => actions.push('tool') }
  state.openCreateToolDialog()
  state.selectProviderRef.value = { open: () => actions.push('provider') }
  state.openCreateModel()
  assert.deepEqual(actions, [
    'workspace-a',
    'workspace-a:SIMPLE',
    'workspace-a:WORK_FLOW',
    'tool',
    'provider',
  ])
})

test('resource paths, totals and category remainders use the four real API responses', async () => {
  const { state, mount } = await component('ResourceAggregation', {
    '@/api/home-page/home': {
      getApplicationAggregation: async () => ({
        data: { total: 8, publish_count: 3, un_publish_count: 5 },
      }),
      getKnowledgeAggregation: async () => ({
        data: { total: 3, document_count: 14, failure_count: 1 },
      }),
      getToolAggregation: async () => ({ data: { total: 10, custom_count: 2, workflow_count: 5 } }),
      getModelAggregation: async () => ({ data: { total: 9, llm_count: 5, embedding_count: 2 } }),
    },
  })
  assert.equal(state.loading.value, true)
  await mount()
  assert.equal(state.loading.value, false)
  const cards = state.resources.value
  assert.deepEqual(
    cards.map((card) => card.path),
    ['/application', '/knowledge', '/tool', '/model'],
  )
  assert.deepEqual(
    cards.map((card) => card.total),
    [8, 3, 10, 9],
  )
  assert.deepEqual(
    cards.map((card) => card.details.map(([, n]) => n)),
    [
      [3, 5],
      [14, 1],
      [2, 5, 3],
      [5, 2, 2],
    ],
  )
  assert.match(source('ResourceAggregation'), /router.push\(item.path\)/)
})

test('denied and incomplete totals never impersonate zero or erase data from another API', async () => {
  let finish
  const pending = new Promise((resolve) => {
    finish = resolve
  })
  const { state, mount } = await component('ResourceAggregation', {
    '@/api/home-page/home': {
      getApplicationAggregation: async () => {
        throw Error('denied')
      },
      getKnowledgeAggregation: async () => ({
        data: { total: 0, document_count: 0, failure_count: 0 },
      }),
      getToolAggregation: async () => ({
        data: { total: 2, custom_count: null, workflow_count: 1 },
      }),
      getModelAggregation: () => pending,
    },
  })
  const task = mount()
  await vue.nextTick()
  assert.equal(state.loading.value, true)
  finish({ data: { total: 1, llm_count: 0, embedding_count: 1 } })
  await task
  const items = state.resources.value
  assert.deepEqual(
    items.map((item) => state.display(item.total)),
    ['—', '0', '2', '1'],
  )
  assert.equal(state.display(items[2].details[2][1]), '—')
  assert.equal(state.display(items[3].details[2][1]), '0')
})

test('monitoring keeps exact totals, suppresses missing values and ignores obsolete filter responses', async () => {
  const pending = []
  const { state } = await component('StatisticsCharts', {
    '@/api/home-page/home': {
      getMonitorAggregation: (args) =>
        new Promise((resolve, reject) => pending.push({ args, resolve, reject })),
    },
  })
  state.changeDayHandle(30)
  assert.equal(state.loading.value, true)
  assert.equal(state.display(0), '—')
  state.changeAgent('test-agent')
  assert.deepEqual(pending[1].args, {
    start_time: 'before-30',
    end_time: '2026-05-15',
    application_id: 'test-agent',
  })
  const daily = {
    day: '2026-05-01',
    customer_num: 5,
    customer_added_count: 0,
    chat_record_count: 9,
    tokens_num: 6,
    star_num: 2,
    trample_num: 1,
  }
  pending[1].resolve({ data: [daily, { ...daily, day: '2026-05-02' }] })
  await vue.nextTick()
  pending[0].resolve({ data: [] })
  await vue.nextTick()
  assert.deepEqual(
    state.statisticsType.value.map((item) => item.sum),
    [[10, 0], [18], [12], [4, 2]],
  )
  assert.equal(state.display(0), '0')
  state.changeDayRangeHandle(['2026-05-01', '2026-05-03'])
  assert.equal(pending[2].args.end_time, '2026-05-03')
  pending[2].reject(Error('denied'))
  await vue.nextTick()
  assert.equal(state.display(0), '—')
  assert.deepEqual(state.data.value, [])
  state.changeDayRangeHandle(null)
  assert.equal(pending[3].args.start_time, 'before-7')
  pending[3].resolve({ data: [{ day: '2026-05-07', customer_num: 0 }] })
  await vue.nextTick()
  assert.equal(state.display(state.statisticsType.value[0].sum[0]), '0')
  assert.equal(state.display(state.statisticsType.value[1].sum[0]), '—')
})

test('custom ranking range survives opening and tab changes, without mutating its parent', async () => {
  const calls = []
  const homeApi = {
    getTokensAggregation: async () => ({ data: 1 }),
    getChatRecordAggregation: async () => ({ data: 1 }),
    getTokensRanking: async (_, p) => {
      calls.push(p)
      return { data: { records: [] } }
    },
    getQuestionsRanking: async (_, p) => {
      calls.push(p)
      return { data: { records: [] } }
    },
  }
  const { state } = await component('RankingDrawer', { '@/api/home-page/home': homeApi })
  const range = { start_time: '2026-02-03', end_time: '2026-02-04' }
  state.open('tokens_agent', 'other', Object.values(range), range)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].start_time, range.start_time)
  state.handleClick('questions_agent')
  assert.equal(calls.length, 2)
  assert.equal(calls[1].end_time, range.end_time)
  state.changeDayRangeHandle(null)
  assert.equal(calls[2].start_time, 'before-7')
  assert.deepEqual(range, { start_time: '2026-02-03', end_time: '2026-02-04' })
})

test('remote agent filter uses the built-in suffix once and keeps live search', async () => {
  const template = sfc('StatisticsCharts').template.content
  const filter = template.match(/<el-select\b[^>]*class="home-agent-filter"[^>]*>/)?.[0] || ''
  assert.match(filter, /\bremote-show-suffix\b/)
  assert.match(filter, /\bfilterable\s+remote\s/)
  assert.match(filter, /:remote-method="getAgentList"/)
  assert.doesNotMatch(template, /suffix-icon|#suffix|<ArrowDown/)
  const queries = []
  const { state } = await component('StatisticsCharts', {
    '@/api/application/application': {
      getApplication: async (paging, params) => {
        queries.push(params.name)
        return { data: { records: [{ id: 'demo', name: params.name }] } }
      },
    },
  })
  await state.getAgentList('demo')
  assert.deepEqual(queries, ['demo'])
  assert.deepEqual(state.agentOptions.value, [{ id: 'demo', name: 'demo' }])
})

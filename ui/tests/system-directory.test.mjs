// Real page templates, Element Plus, table and list. All accounts and API responses are local fixtures.
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { readFileSync } from 'node:fs'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<div id="app"></div>', { pretendToBeVisual: true })
for (const key of [
  'window', 'document', 'Node', 'Element', 'SVGElement', 'HTMLElement', 'HTMLInputElement',
  'MutationObserver', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame',
  'navigator', 'Event', 'MouseEvent', 'CustomEvent',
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
const { parse, compileScript, compileStyleAsync } = await import('vue/compiler-sfc')
const { transformWithEsbuild } = await import('vite')
const { default: ElementPlus } = await import('element-plus')
const { Search, UserFilled, Plus, SuccessFilled } = await import('@element-plus/icons-vue')
const flush = async () => {
  await new Promise(resolve => setImmediate(resolve))
  await vue.nextTick()
}
const get = selector => document.querySelector(selector)
const all = selector => [...document.querySelectorAll(selector)]
const pageSizeText = vue.ref('Rows per page')
const t = key => key === 'common.pages.pageSize' ? pageSizeText.value : key
const calls = []
const people = [
  { id: 'a', username: 'Ada', nick_name: 'Ada', source: 'LOCAL', is_active: true, role: 'ADMIN' },
  { id: 'b', username: 'Bo', nick_name: 'Bo', source: 'OIDC', is_active: false, role: 'USER' },
]
const api = {
  async getUserManage(page, params) {
    calls.push({ page: page.current_page, params })
    const records = people.filter(row => Object.entries(params).every(([k, v]) => row[k] === v))
    return { data: { records, total: records.length } }
  },
  async getSystemWorkspaceList() {
    return { data: [{ id: 'default', name: 'Main' }, { id: 'team', name: 'Sales' }] }
  },
  async getRoleList() {
    return { data: {
      internal_role: [{ id: 'basic', role_name: 'Basic', internal: true }],
      custom_role: [{ id: 'editor', role_name: 'Editor', type: 'USER' }],
    } }
  },
}
const drawer = {
  setup(_, { expose }) {
    expose({ open: value => calls.push({ open: value }) })
    return () => null
  },
}
const account = {
  userInfo: { id: 'a' },
  hasRoleManagement: () => true,
  isEE: () => false,
  isPE: () => false,
  hasLocalCapability: name => name === 'authentication_settings',
}

async function load(file) {
  const { descriptor, errors } = parse(readFileSync(file, 'utf8'), { filename: file })
  assert.deepEqual(errors, [])
  const source = compileScript(descriptor, { id: 'directory', inlineTemplate: true }).content
  const { code } = await transformWithEsbuild(source, 'directory.ts', { format: 'cjs', target: 'es2022' })
  const mocks = {
    vue,
    '@/stores': () => ({ user: account, common: {} }),
    '@/locales': { t },
    '@/utils/common': { i18n_name: value => value },
    '@/utils/time': { datetimeFormat: () => '' },
    '@/api/system/user-manage': api,
    '@/utils/permission/data': { RoleConst: {}, PermissionConst: {} },
    '@/utils/permission/type': { ComplexPermission: class {} },
    '@/utils/permission/index': { hasPermission: () => true },
    '@/utils/message': { MsgConfirm: () => Promise.reject('cancel') },
    './index': { roleTypeMap: { USER: 'Member' } },
  }
  const module = { exports: {} }
  const localImport = id => {
    if (id.startsWith('./component/')) return drawer
    if (id.startsWith('@/utils/dynamics-api/permission-api')) return { loadPermissionApi: () => api }
    assert.ok(Object.hasOwn(mocks, id), 'Unexpected dependency: ' + id)
    return mocks[id]
  }
  new Function('module', 'exports', 'require', code)(module, module.exports, localImport)
  return module.exports.default
}

const AppTable = await load('src/components/app-table/index.vue')
const CommonList = await load('src/components/common-list/index.vue')
const root = 'src/views/system/'
async function mount(ctx, page) {
  calls.length = 0
  const app = vue.createApp(await load(root + page + '/index.vue'))
  app.config.globalProperties.$t = t
  app.use(ElementPlus)
  app.directive('hasPermission', {})
  app.component('InfiniteScroll', (_, { slots }) => slots.default())
  for (const [name, component] of Object.entries({
    AppTable, CommonList, Search, UserFilled, Plus, SuccessFilled, TagGroup: drawer, AppIcon: drawer,
  })) app.component(name, component)
  app.mount('#app')
  ctx.after(() => app.unmount())
  await flush()
}
async function search(value) {
  const field = get('.directory-toolbar input.el-input__inner')
  field.value = value
  field.dispatchEvent(new Event('input', { bubbles: true }))
  await vue.nextTick()
  field.dispatchEvent(new Event('change', { bubbles: true }))
  await flush()
}

test('users retain on-change search, selection, protected accounts and role action', async ctx => {
  await mount(ctx, 'user-manage')
  const size = get('.el-pagination__sizes input[role=combobox]')
  assert.equal(size.getAttribute('aria-label'), 'Rows per page')
  pageSizeText.value = '每页条数'
  await flush()
  assert.equal(size.getAttribute('aria-label'), '每页条数')
  size.setAttribute('aria-label', 'Existing name')
  pageSizeText.value = 'Rows per page'
  await flush()
  assert.equal(size.getAttribute('aria-label'), 'Existing name')
  assert.equal(get('.directory-filter input[role=combobox]').getAttribute('aria-label'), 'common.search')
  const actions = all('.directory-actions button')
  assert.equal(actions.length, 3)
  assert.equal(actions[1].disabled, true)
  const rows = all('.el-table__body tr input.el-checkbox__original')
  assert.equal(rows.length, 2)
  rows[1].click()
  await flush()
  assert.match(get('.directory-selected').textContent, /1/)
  assert.equal(actions[2].disabled, false)
  actions[1].click()
  assert.deepEqual(calls.at(-1), { open: ['b'] })
  rows[0].click()
  await flush()
  assert.equal(actions[2].disabled, true)
  await search('Bo')
  assert.deepEqual(calls.at(-1), { page: 1, params: { username: 'Bo' } })
  assert.equal(all('.el-table__body tr').length, 1)
  await search('missing')
  assert.equal(get('.el-table__empty-text').textContent.trim(), 'common.noData')
  await search('')
  assert.deepEqual(calls.at(-1), { page: 1, params: {} })
})

for (const [page, first, second] of [['role', 'Basic', 'Editor'], ['workspace', 'Main', 'Sales']]) {
  test(page + ' keeps selection through search and can open the create dialog', async ctx => {
    await mount(ctx, page)
    const title = () => get('.directory-detail h4').textContent.trim()
    assert.equal(title(), first)
    await search(second.toUpperCase())
    const matches = all('.common-list li.cursor')
    assert.equal(matches.length, 1)
    const choice = matches[0].querySelector('button.directory-choice')
    assert.equal(choice.getAttribute('aria-pressed'), 'false')
    choice.click()
    await flush()
    assert.equal(title(), second)
    assert.equal(choice.getAttribute('aria-pressed'), 'true')
    await search('missing')
    assert.equal(all('.common-list li.cursor').length, 0)
    assert.match(get('.directory-empty').textContent, /common.noData/)
    assert.equal(title(), second)
    await search('')
    assert.equal(all('.common-list li.cursor').length, 2)
    assert.match(get('.common-list li.cursor.active').textContent, new RegExp(second))
    get('.directory-actions button').click()
    assert.deepEqual(calls.at(-1), { open: undefined })
  })
}

test('shared scoped styles compile and preserve stacking, wrap and horizontal table containment', async () => {
  const filename = root + 'system-directory.scss'
  const { code, errors } = await compileStyleAsync({
    filename, source: readFileSync(filename, 'utf8'), id: 'data-v-directory',
    scoped: true, preprocessLang: 'scss',
  })
  assert.deepEqual(errors, [])
  assert.match(code, /\.directory-grid\[data-v-directory\]/)
  assert.match(code, /@media[^{}]+max-width:[\s\S]+grid-template-columns: minmax\(0, 1fr\)/)
  assert.match(code, /\.directory-actions[^{}]*\{[^{}]*flex-wrap: wrap/)
  assert.match(code, /\.app-table__pagination[^{}]*\{[^{}]*overflow-x: auto/)
})

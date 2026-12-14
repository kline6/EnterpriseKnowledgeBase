import assert from 'node:assert/strict'
import { after, beforeEach, test } from 'node:test'
import { createPinia } from 'pinia'
import { createServer } from 'vite'
import * as vueRouter from 'vue-router'

// Keep the real route table, permission evaluator and HTTP interceptors. Substitute
// only the browser, visual components, account store and network transport.
const state = {
  roles: ['ADMIN'],
  permissions: [],
  edition: 'X-PACK-EE',
  capabilities: [],
  errors: [],
  authenticated: true,
}
const user = {
  userInfo: {},
  getWorkspaceId: () => 'default',
  getLanguage: () => 'zh-CN',
  getRole: () => state.roles,
  getPermissions: () => state.permissions,
  getEdition: () => state.edition,
  hasLocalCapability: name => state.edition === 'KLINE' && state.capabilities.includes(name),
}
const login = { getToken: () => state.authenticated ? 'fixture' : null }
globalThis.window = { Kline: { prefix: '/admin' } }
globalThis.fixtures = { user, login, state, vueRouter }
const mocks = {
  '@/api/user/user': 'export default { getProfile: async () => ({ data: globalThis.fixtures.state.profile }) }',
  '@/api/user/login': 'export default {}',
  '@/locales/index': 'export const getBrowserLang = () => "en-US", localeConfigKey = "locale"',
  '@/utils/theme': 'export const defaultPlatformSetting = {}',
  '@/stores': 'export default () => globalThis.fixtures',
  '@/utils/common': 'export const isFunction = value => typeof value === "function"',
  '@/locales': 'export const t = key => key',
  '@/utils/message': 'export const MsgError = msg => globalThis.fixtures.state.errors.push(msg)',
  nprogress: 'export default { configure() {}, start() {}, done() {} }',
  'vue-router': `
    const { createRouter, createMemoryHistory, useRoute } = globalThis.fixtures.vueRouter
    export { createRouter, createMemoryHistory as createWebHistory, useRoute }
  `,
}
const server = await createServer({
  configFile: false,
  ssr: { noExternal: ['vue-router', 'nprogress'] },
  appType: 'custom',
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true, include: [] },
  plugins: [{
    name: 'test-admin-dependencies',
    enforce: 'pre',
    resolveId(id, importer) {
      if (Object.hasOwn(mocks, id)) return '\0' + id
      if (id.startsWith('@/')) return this.resolve('/src/' + id.slice(2), importer, { skipSelf: true })
    },
    load(id) {
      if (id.startsWith('\0')) return mocks[id.slice(1)]
      if (id.endsWith('/src/stores/modules/theme.ts')) {
        return 'export default () => ({ setTheme() {}, theme() { globalThis.fixtures.state.themeCalls++ } })'
      }
      if (id.endsWith('.vue')) return 'export default {}'
    },
  }],
})
after(async () => {
  await server.close()
  delete globalThis.window
  delete globalThis.fixtures
})
const { default: router } = await server.ssrLoadModule('/src/router/index.ts')
const { request } = await server.ssrLoadModule('/src/request/index.ts')
const { default: authorization } = await server.ssrLoadModule(
  '/src/api/system-resource-management/resource-authorization.ts',
)

beforeEach(() => {
  state.roles = ['ADMIN']
  state.permissions = []
  state.edition = 'X-PACK-EE'
  state.capabilities = []
  state.authenticated = true
  state.errors = []
})

test('system root and all menu groups resolve to real pages on refresh', async () => {
  for (const [group, leaf] of Object.entries({
    '/system': '/system/user',
    '/system/resource-management': '/system/resource-management/application',
    '/system/authorization': '/system/authorization/application',
    '/system/shared': '/system/shared/knowledge',
    '/system/chat': '/system/chat/chat-user',
    '/system/setting': '/system/setting/theme',
  })) {
    await router.push(group + '/?page=2#section')
    assert.equal(router.currentRoute.value.fullPath, leaf + '?page=2#section')
    assert.equal(router.currentRoute.value.href, '/admin' + leaf + '?page=2#section')
  }
})

test('access checks select allowed descendants and reject unavailable groups and leaves', async () => {
  state.roles = []
  state.permissions = ['EMAIL_SETTING:READ']
  state.edition = 'X-PACK-CE'
  for (const group of ['/system', '/system/setting']) {
    await router.push(group)
    assert.equal(router.currentRoute.value.path, '/system/email')
  }
  for (const path of ['/system/shared', '/system/shared/tool', '/system/resource-management/model']) {
    await router.push(path)
    assert.equal(router.currentRoute.value.name, 'noPermissionD')
  }
  state.authenticated = false
  await router.push('/system')
  assert.equal(router.currentRoute.value.path, '/login')
})

test('the public OIDC callback does not change system-page access', async () => {
  state.authenticated = false
  await router.push('/login/oidc/callback')
  assert.equal(router.currentRoute.value.name, 'OidcCallback')
  assert.equal(router.currentRoute.value.href, '/admin/login/oidc/callback')
  await router.push('/system/role')
  assert.equal(router.currentRoute.value.name, 'login')
})

test('OIDC user and admin landings still honor the existing role policy', async () => {
  state.edition = 'KLINE'
  state.capabilities = ['role_management', 'authentication_settings']
  state.roles = ['USER:/WORKSPACE/default']
  await router.push({ name: 'home' })
  assert.equal(router.currentRoute.value.path, '/home')
  await router.push('/system/role')
  assert.equal(router.currentRoute.value.name, 'noPermissionD')
  state.roles = ['ADMIN']
  await router.push('/system/role')
  assert.equal(router.currentRoute.value.path, '/system/role')
})

test('Kline capabilities and normal permissions are independently required', async () => {
  state.edition = 'KLINE'
  for (const [capability, path] of Object.entries({
    workspace: '/system/workspace',
    role_management: '/system/role',
    resource_management: '/system/resource-management/model',
    shared_resources: '/system/shared/tool',
    chat_user_management: '/system/chat/group',
    authentication_settings: '/system/authentication',
    appearance_settings: '/system/setting/theme',
    operation_log: '/operate',
  })) {
    state.capabilities = []
    state.roles = ['ADMIN']
    await router.push(path)
    assert.equal(router.currentRoute.value.name, 'noPermissionD', path)
    state.capabilities = [capability]
    state.roles = []
    await router.push(path)
    assert.equal(router.currentRoute.value.name, 'noPermissionD', path)
    state.roles = ['ADMIN']
    await router.push(path)
    assert.equal(router.currentRoute.value.path, path)
  }
  state.roles = []
  state.permissions = ['SYSTEM_TOOL:READ']
  state.capabilities = ['shared_resources']
  await router.push('/system/shared')
  assert.equal(router.currentRoute.value.path, '/system/shared/tool')
  state.edition = 'X-PACK-PE'
  state.roles = ['ADMIN']
  await router.push('/system/shared')
  assert.equal(router.currentRoute.value.name, 'noPermissionD')
  await router.push('/system/role')
  assert.equal(router.currentRoute.value.path, '/system/role')
})

test('local directory grants route ordinary users to only the selected directory', async () => {
  state.edition = 'KLINE'
  state.capabilities = ['role_management']
  state.roles = ['USER', 'USER:/WORKSPACE/default']
  for (const [grant, path, other] of [
    ['ROLE:READ', '/system/role', '/system/user'],
    ['USER_MANAGEMENT:READ', '/system/user', '/system/role'],
  ]) {
    state.permissions = [grant]
    await router.push('/system')
    assert.equal(router.currentRoute.value.path, path)
    await router.push(other)
    assert.equal(router.currentRoute.value.name, 'noPermissionD')
    state.permissions = []
    await router.push(path)
    assert.equal(router.currentRoute.value.name, 'noPermissionD')
  }
})

test('shared resource management is distinct from cross-workspace authorization', async () => {
  for (const type of ['knowledge', 'model', 'tool']) {
    const { default: shared } = await server.ssrLoadModule('/src/permission/' + type + '/system-share.ts')
    state.edition = 'KLINE'
    state.capabilities = ['workspace', 'shared_resources']
    assert.equal(shared.auth_to_workspace(), false)
    state.edition = 'X-PACK-EE'
    assert.equal(shared.auth_to_workspace(), true)
    state.roles = []
    assert.equal(shared.auth_to_workspace(), false)
    state.roles = ['ADMIN']
  }
})

test('real profile store keeps Kline independent of licensed editions and untrusted flags', async () => {
  const { default: useUser } = await server.ssrLoadModule('/src/stores/modules/user.ts')
  const account = useUser(createPinia())
  account.userInfo = { permissions: ['ROLE:READ'], role: ['ADMIN'] }
  assert.equal(account.isPE(), false)
  assert.equal(account.isEE(), false)
  state.themeCalls = 0
  state.profile = {
    edition: 'KLINE',
    license_is_valid: false,
    capabilities: ['role_management', 'appearance_settings'],
  }
  await account.asyncGetProfile()
  assert.equal(account.getEditionName(), 'KLINE')
  assert.equal(account.getEdition(), 'KLINE')
  assert.equal(account.hasLocalCapability('role_management'), true)
  assert.equal(account.hasLocalCapability('workspace'), false)
  assert.equal(account.isExpire(), false)
  assert.deepEqual(account.getPermissions(), ['ROLE:READ'])
  assert.equal(state.themeCalls, 1)
  state.profile = { edition: 'KLINE', capabilities: 'role_management', license_is_valid: true }
  await account.asyncGetProfile()
  assert.equal(account.isPE(), false)
  assert.equal(account.isEE(), false)
  assert.equal(account.hasLocalCapability('role_management'), false)
  state.profile = { edition: 'PE', capabilities: ['role_management'], license_is_valid: 'false' }
  await account.asyncGetProfile()
  assert.equal(account.isPE(), false)
  assert.equal(account.isExpire(), true)
  assert.equal(account.hasLocalCapability('role_management'), false)
  state.profile.license_is_valid = true
  await account.asyncGetProfile()
  assert.equal(account.isPE(), true)
  assert.equal(account.isEE(), false)
  assert.equal(account.getEdition(), 'X-PACK-PE')
  assert.equal(account.hasLocalCapability('role_management'), false)
})

test('API 404 rejects without navigating; unmatched browser paths keep their 404 page', async () => {
  await router.push('/404')
  await router.push('/system/user')
  const error = new Error('Not found')
  request.defaults.adapter = async config => {
    error.response = { status: 404, config, data: { message: 'HTTP_404_NOT_FOUND' } }
    throw error
  }
  await assert.rejects(request.get('/user_manage/1/20'), err => err === error)
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(router.currentRoute.value.path, '/system/user')
  assert.deepEqual(state.errors, ['common.notFound.api'])
  await assert.rejects(request.get('/application/authentication'))
  assert.equal(state.errors.length, 1)
  await router.push('/system/unknown-page')
  assert.equal(router.currentRoute.value.name, '404')
})

test('resource management requests use the workspace member-permission contract', async () => {
  const calls = []
  request.defaults.adapter = async config => {
    calls.push([config.method, request.getUri(config), config.data])
    return { status: 200, data: { code: 200, data: {} }, config }
  }
  const path = '/admin/api/workspace/team/resource_user_permission/resource/doc/resource/KNOWLEDGE'
  const body = [{ user_id: 'member', permission: 'VIEW' }]
  await authorization.getResourceAuthorization('team', 'doc', 'KNOWLEDGE', {
    current_page: 2,
    page_size: 10,
  })
  await authorization.putResourceAuthorization('team', 'doc', 'KNOWLEDGE', body)
  assert.deepEqual(calls, [['get', path + '/2/10', undefined], ['put', path, JSON.stringify(body)]])
})

test('profile outages use the service page, while a 401 returns to login', async () => {
  const removed = []
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { removeItem: key => removed.push(key) },
  })
  try {
    user.userInfo = null
    user.profile = async () => {
      user.userInfo = {}
      throw { response: { status: 503 } }
    }
    await router.push('/system')
    assert.equal(router.currentRoute.value.name, 'NoService')
    assert.equal(user.userInfo, null)
    assert.deepEqual(removed, [])
    user.profile = async () => { throw { response: { status: 401 } } }
    await router.push('/system')
    assert.equal(router.currentRoute.value.name, 'login')
    assert.deepEqual(removed, ['token', 'userInfo'])
  } finally {
    user.userInfo = {}
    delete user.profile
    delete globalThis.localStorage
  }
})

test('chat profile failure completes both authenticated and public navigation', async () => {
  const { default: chat } = await server.ssrLoadModule('/src/router/chat/index.ts')
  let status = 503
  for (const authenticated of [true, false]) {
    globalThis.fixtures.chatUser = {
      isAuthentication: async () => authenticated,
      setAccessToken() {},
      getToken: () => 'fixture',
      anonymousAuthentication: async () => {},
      applicationProfile: async () => { throw { response: { status } } },
    }
    await chat.push('/404')
    await chat.push('/sample/')
    assert.equal(chat.currentRoute.value.name, 'NoService')
  }
  status = 401
  globalThis.fixtures.chatUser.isAuthentication = async () => true
  await chat.push('/sample/')
  assert.equal(chat.currentRoute.value.path, '/login/sample')
})

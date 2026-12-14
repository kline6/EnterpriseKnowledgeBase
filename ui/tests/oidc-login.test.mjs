// Real Vue/Element Plus login components in an isolated DOM; identity responses and
// account data are synthetic. These cases are not a live identity-provider test.
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { readFileSync } from 'node:fs'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<!DOCTYPE html><div id="app"></div>', {
  url: 'http://127.0.0.1/company/admin/login',
  pretendToBeVisual: true,
})
for (const name of [
  'window',
  'document',
  'Node',
  'Element',
  'SVGElement',
  'HTMLElement',
  'HTMLInputElement',
  'MutationObserver',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
  'localStorage',
  'navigator',
  'Event',
  'MouseEvent',
  'CustomEvent',
]) {
  Object.defineProperty(globalThis, name, { configurable: true, value: dom.window[name] })
}
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver = globalThis.ResizeObserver
window.Kline = { prefix: '/company/admin' }
const vue = await import('vue')
const pinia = await import('pinia')
const { compileScript, parse } = await import('vue/compiler-sfc')
const { transformWithEsbuild } = await import('vite')
const { default: ElementPlus } = await import('element-plus')
const flush = async () => {
  await new Promise((resolve) => setImmediate(resolve))
  await vue.nextTick()
}

after(() => dom.window.close())

async function load(file, overrides = {}, env = window) {
  let source = readFileSync(file, 'utf8')
  if (file.endsWith('.vue')) {
    const { descriptor, errors } = parse(source, { filename: file })
    assert.deepEqual(errors, [])
    source = compileScript(descriptor, { id: 'ui-test', inlineTemplate: true }).content
  }
  const { code } = await transformWithEsbuild(source, 'fixture.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const modules = { vue, pinia, ...overrides }
  const module = { exports: {} }
  const execute = new Function('module', 'exports', 'require', 'window', code)
  execute(module, module.exports, (id) => modules[id] ?? {}, env)
  return module.exports
}

const layout = {
  setup:
    (_, { slots }) =>
    () =>
      vue.h('section', slots.default?.()),
}
const route = { fullPath: '/login', query: {} }
const router = {
  replace: async (to) => {
    router.to = to
  },
}
const locale = vue.ref('en-US')
const en = (await load('src/locales/lang/en-US/views/login.ts')).default
const t = (key) =>
  key
    .replace(/^views\.login\./, '')
    .split('.')
    .reduce((o, k) => o?.[k], en) || key
const where = []
const oidc = await load(
  'src/api/user/oidc.ts',
  {},
  {
    Kline: window.Kline,
    get history() {
      return window.history
    },
    get location() {
      return {
        pathname: window.location.pathname,
        origin: window.location.origin,
        search: window.location.search,
        assign: (url) => where.push(url),
      }
    },
  },
)
const useUser = pinia.defineStore('fixture-user', {
  state: () => ({ userInfo: null }),
  actions: {
    async asyncGetProfile() {},
    hasLocalCapability: (name) => name === 'authentication_settings',
    getLanguage: () => 'en-US',
    async profile() {
      if (current.profileOutage) throw new Error('fixture service unavailable')
      this.userInfo = { id: current.id, role: [current.role] }
    },
  },
})
const loginStore = await load('src/stores/modules/login.ts', {
  './user': useUser,
  '@/api/user/oidc': oidc,
  '@/api/user/login': { logout: async () => ({ code: 200 }) },
})
const store = pinia.createPinia()
pinia.setActivePinia(store)
const user = useUser(store)
const login = loginStore.default(store)
const deps = {
  'vue-router': { useRoute: () => route, useRouter: () => router },
  'vue-i18n': { useI18n: () => ({ locale }) },
  '@/locales': { t },
  '@/stores': () => ({ login, user, theme: {} }),
  '@/api/user/oidc': oidc,
  '@/layout/login-layout/LoginContainer.vue': layout,
  '@/layout/login-layout/LoginLayout.vue': layout,
}
let methods
const loginPage = (
  await load('src/views/login/index.vue', {
    ...deps,
    '@/api/system-settings/auth-setting': {
      getLoginAuthSetting: async () => {
        if (methods === null) throw new Error('unavailable')
        return { data: { login_methods: methods } }
      },
    },
  })
).default
let pending
const callbackPage = (
  await load('src/views/login/OidcCallback.vue', {
    ...deps,
    '@/router': {
      takeOidcResponse: () => {
        const p = pending
        pending = null
        return p
      },
    },
  })
).default

async function render(page) {
  const app = vue.createApp(page)
  app.config.globalProperties.$t = t
  app.use(ElementPlus)
  app.mount('#app')
  await flush()
  return app
}
const text = () => document.getElementById('app').textContent
test('admin login always offers local sign-in and shows SSO only when deployed', async () => {
  for (methods of [['LOCAL'], ['LOCAL', 'OIDC'], null]) {
    const app = await render(loginPage)
    assert.equal(document.querySelectorAll('input').length, 2)
    const button = [...document.querySelectorAll('button')].find((b) =>
      b.textContent.includes('OIDC'),
    )
    assert.equal(!!button, !!methods?.includes('OIDC'))
    if (button) button.click()
    if (methods === null) assert(text().includes(en.oidc.unavailable))
    app.unmount()
  }
  assert.deepEqual(where, ['/company/admin/api/login/oidc/start'])
  assert.equal(oidc.oidcRedirectUri(), 'http://127.0.0.1/company/admin/login/oidc/callback')
})

let current
const calls = []
globalThis.fetch = async (url, init) => {
  calls.push([url, init.method, init.credentials, Object.keys(JSON.parse(init.body)).sort()])
  return current.allowed
    ? { ok: true, json: async () => ({ code: 200, data: { token: 'fixture-' + current.id } }) }
    : { ok: false, status: 403 }
}
test('30 fictional UI profiles: 28 linked, one disabled, one unassigned', async () => {
  for (let i = 1; i <= 30; i++) {
    const id = 'fiction_' + String(i).padStart(2, '0')
    current = { id, role: i === 1 ? 'ADMIN' : 'USER', allowed: i <= 28 }
    router.to = null
    window.history.replaceState(
      null,
      '',
      '/company/admin/login/oidc/callback?code=sample&state=fixture',
    )
    pending = oidc.readOidcResponse()
    assert.equal(window.location.search, '')
    const app = await render(callbackPage)
    assert.deepEqual(calls.at(-1), [
      '/company/admin/api/login/oidc/callback',
      'POST',
      'same-origin',
      ['code', 'state'],
    ])
    if (current.allowed) {
      assert.equal(router.to.name, 'home')
      assert.equal(user.userInfo.id, id)
      assert.deepEqual(user.userInfo.role, [current.role])
      await login.logout()
    } else {
      assert.deepEqual(router.to, {
        name: 'login',
        query: { login_mode: 'manual', oidc_error: 'failed' },
      })
    }
    assert.equal(user.userInfo, null)
    assert.equal(login.getToken(), null)
    app.unmount()
  }
  assert.equal(calls.length, 30)
})

test('cancellation and declined sign-ins return to a readable local form', async () => {
  for (const [query, expected] of [
    ['?error=access_denied&state=fixture', 'cancelled'],
    ['', 'failed'],
  ]) {
    current = { allowed: false }
    pending = null
    window.history.replaceState(null, '', '/company/admin/login/oidc/callback' + query)
    pending = oidc.readOidcResponse()
    const cb = await render(callbackPage)
    assert.equal(router.to.query.oidc_error, expected)
    cb.unmount()
    route.query = router.to.query
    methods = ['LOCAL', 'OIDC']
    const app = await render(loginPage)
    assert(text().includes(en.oidc[expected]))
    assert.equal(document.querySelectorAll('input').length, 2)
    app.unmount()
  }
  assert.deepEqual(calls.at(-1)[3], ['error', 'state'])
})

test('provider issuer is passed through; a failed profile fetch leaves no active account', async () => {
  current = { id: 'fixture', allowed: true, profileOutage: true }
  window.history.replaceState(
    null,
    '',
    '/company/admin/login/oidc/callback?code=sample&state=fixture&iss=issuer',
  )
  pending = oidc.readOidcResponse()
  assert.deepEqual(pending, { code: 'sample', state: 'fixture', iss: 'issuer' })
  const app = await render(callbackPage)
  assert.equal(router.to.query.oidc_error, 'failed')
  assert.equal(login.getToken(), null)
  assert.equal(user.userInfo, null)
  app.unmount()
})

test('administrators see a read-only deployment status, chat does not offer admin SSO', async () => {
  const empty = { setup: () => () => vue.h('div') }
  const components = Object.fromEntries(
    ['LDAP', 'CAS', 'SCAN', 'OAuth2', 'Saml2'].map((name) => [
      './component/' + name + '.vue',
      empty,
    ]),
  )
  const draft = { setup: () => () => vue.h('div', 'provider draft editor') }
  for (const enabled of [true, false]) {
    const admin = (
      await load('src/views/system-setting/authentication/index.vue', {
        ...deps,
        ...components,
        './component/OIDC.vue': draft,
        './component/Setting.vue': {
          emits: ['oidc-status'],
          setup: (_, { emit }) => {
            vue.onMounted(() => emit('oidc-status', enabled))
            return () => vue.h('div')
          },
        },
      })
    ).default
    const app = await render(admin)
    assert(text().includes(enabled ? en.oidc.enabled : en.oidc.disabled))
    assert(text().includes(oidc.oidcRedirectUri()))
    assert(!text().includes('provider draft editor'))
    app.unmount()
  }
  const chat = (
    await load('src/views/system-chat-user/authentication/index.vue', {
      ...deps,
      ...components,
      './component/OIDC.vue': draft,
    })
  ).default
  const app = await render(chat)
  assert(text().includes(en.oidc.chatUnavailable))
  assert(!text().includes('provider draft editor'))
  app.unmount()
})

// Run from ui/. Only the loopback Vite fixture receives HTTP requests. Never proxy to the application.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createServer as httpServer } from 'node:http'
import { test } from 'node:test'
import { createServer as viteServer, loadConfigFromFile } from 'vite'
import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import vue from '@vitejs/plugin-vue'

const offline = {
  configFile: false,
  logLevel: 'error',
  server: { middlewareMode: true, hmr: false, ws: false, watch: null, preTransformRequests: false },
  optimizeDeps: { noDiscovery: true, include: [] },
}

for (const [name, mode, entry, paths] of [
  [
    'admin',
    'development',
    'main',
    [
      '/login',
      '/login/oidc/callback',
      '/system/user',
      '/system/role',
      '/system/workspace',
      '/system/resource-management/model',
    ],
  ],
  [
    'chat',
    'chat',
    'chat',
    ['/fixture/', '/share/fixture', '/login/fixture', '/404', '/no-service'],
  ],
]) {
  test(name + ': direct visits use the right Kline application', async (t) => {
    const { config } = await loadConfigFromFile(
      { command: 'serve', mode },
      './vite.config.ts',
      undefined,
      'error',
      undefined,
      'runner',
    )
    const vite = await viteServer({
      ...config,
      ...offline,
      mode,
      plugins: config.plugins.filter((plugin) => plugin?.name !== 'rename-html'),
    })
    t.after(() => vite.close())
    assert.equal(vite.config.server.proxy, undefined)
    const local = httpServer(vite.middlewares)
    await new Promise((ok, fail) => local.once('error', fail).listen(0, '127.0.0.1', ok))
    t.after(() => new Promise((done) => local.close(done)))
    const base = 'http://127.0.0.1:' + local.address().port + '/' + name
    for (const path of paths) {
      const response = await fetch(base + path, {
        redirect: 'error',
        headers: { accept: 'text/html', connection: 'close' },
        signal: AbortSignal.timeout(5000),
      })
      const body = await response.text()
      assert.equal(response.status, 200, path)
      assert.match(body, /<title>Kline<\/title>/)
      assert.ok(body.includes("prefix: '/" + name + "'"), path)
      assert.ok(body.includes('/' + name + '/src/' + entry + '.ts'), path)
    }
    const icon = await fetch(base + '/favicon.ico', {
      redirect: 'error',
      headers: { connection: 'close' },
      signal: AbortSignal.timeout(5000),
    })
    assert.equal(icon.status, 200)
    assert.deepEqual(Buffer.from(await icon.arrayBuffer()), readFileSync('public/favicon.ico'))
  })
}

// Exercise real Vue templates and the theme resolver. The store and layout components are fixtures.
test('stored and fallback login themes resolve under a nested public prefix', async (t) => {
  const fixtures = {
    '@/stores': 'export default () => ({ theme: window.testTheme })',
    '@/locales': 'export const t = key => key',
    '@/locales/index':
      'export const langList = {value: []}, localeConfigKey = "locale", getBrowserLang = () => "en-US"',
  }
  const vite = await viteServer({
    ...offline,
    plugins: [
      vue(),
      {
        name: 'theme-props',
        enforce: 'pre',
        resolveId(id, importer) {
          if (Object.hasOwn(fixtures, id)) return '\0' + id
          if (id.startsWith('@/'))
            return this.resolve('/src/' + id.slice(2), importer, { skipSelf: true })
        },
        load(id) {
          if (id.startsWith('\0')) return fixtures[id.slice(1)]
        },
      },
    ],
  })
  t.after(() => vite.close())
  const { default: login } = await vite.ssrLoadModule('/src/layout/login-layout/LoginLayout.vue')
  const { default: logo } = await vite.ssrLoadModule('/src/components/logo/LogoFull.vue')
  const { themeList, getThemeImg } = await vite.ssrLoadModule('/src/utils/theme.ts')
  const previous = globalThis.window
  globalThis.window = { Kline: { prefix: '/nested/admin' } }
  t.after(() => {
    if (previous === undefined) delete globalThis.window
    else globalThis.window = previous
  })
  async function render(themeInfo) {
    window.testTheme = {
      themeInfo,
      isDefaultTheme: () => !themeInfo?.theme || themeInfo.theme === themeList[0].value,
    }
    const app = createSSRApp(() => h(login, { lang: false }, () => h(logo)))
    for (const name of [
      'ElRow',
      'ElCol',
      'ElDropdown',
      'ElDropdownMenu',
      'ElDropdownItem',
      'ElIcon',
      'ElButton',
      'ArrowDown',
      'Check',
    ]) {
      app.component(name, (_, { slots }) => h('div', null, slots.default?.()))
    }
    return renderToString(app)
  }
  const first = await render(null)
  assert.ok(first.includes('/nested/admin/theme/default.jpg'))
  assert.ok(first.includes('alt="Kline"'))
  for (const { value, loginBackground } of themeList) {
    assert.equal(getThemeImg(value), loginBackground)
    const body = await render({ theme: value })
    assert.ok(body.includes('/nested/admin/theme/' + loginBackground + '.jpg'))
    assert.match(body, /alt="Kline"|<title[^>]*>Kline<\/title>/)
    assert.ok(readFileSync('public/theme/' + loginBackground + '.jpg').length > 0)
  }
  const unknown = await render({ theme: '#123456' })
  assert.ok(unknown.includes('/nested/admin/theme/default.jpg'))
  assert.match(unknown, /<title[^>]*>Kline<\/title>/)
  const custom = await render({
    theme: '#123456',
    title: 'Example Inc',
    loginLogo: '/custom/logo.png',
    loginImage: '/custom/back.jpg',
  })
  assert.ok(custom.includes('/custom/back.jpg'))
  assert.ok(custom.includes('src="/custom/logo.png"'))
  assert.ok(custom.includes('alt="Example Inc"'))
})

// A literal translation key is a visible failure in both button tooltips and screen-reader labels.
test('directory and pagination labels resolve in all bundled locales', async (t) => {
  const vite = await viteServer(offline)
  t.after(() => vite.close())
  const files = [
    'src/components/app-table/index.vue',
    'src/views/system/user-manage/index.vue',
    'src/views/system/role/index.vue',
    'src/views/system/role/component/Member.vue',
    'src/views/system/role/component/PermissionConfiguration.vue',
    'src/views/system/workspace/index.vue',
    'src/views/system/workspace/component/Member.vue',
  ]
  const keys = new Set()
  for (const file of files) {
    const source = readFileSync(file, 'utf8')
    for (const match of source.matchAll(/\bt\(\s*['"]([\w.-]+)['"]/g)) keys.add(match[1])
  }
  assert.ok(keys.has('common.pages.pageSize'))
  for (const locale of ['en-US', 'zh-CN', 'zh-Hant']) {
    const { default: messages } = await vite.ssrLoadModule(
      '/src/locales/lang/' + locale + '/index.ts',
    )
    const missing = [...keys].filter((key) => {
      const value = key.split('.').reduce((obj, part) => obj?.[part], messages)
      return typeof value !== 'string' || !value.trim() || value === key
    })
    assert.deepEqual(missing, [], locale + ' directory translations')
  }
})

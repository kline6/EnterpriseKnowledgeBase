import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, test } from 'node:test'
import { parseEnv } from 'node:util'
import { createServer } from 'vite'

const read = file => readFileSync(new URL('../' + file, import.meta.url), 'utf8')
const server = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true, include: [] },
  plugins: [{
    name: 'branding-fixtures',
    resolveId(id) {
      if (id === '@/locales') return '\0locales'
    },
    load(id) {
      if (id === '\0locales') return 'export const t = key => key'
    },
  }],
})
after(() => server.close())

test('admin, chat and reset-to-default settings use the Kline product name', async () => {
  const { defaultSetting } = await server.ssrLoadModule('/src/utils/theme.ts')
  assert.equal(defaultSetting.title, 'Kline')
  for (const file of ['env/.env', 'env/.env.chat']) {
    const env = parseEnv(read(file))
    assert.equal(env.VITE_APP_TITLE, defaultSetting.title)
    assert.match(read(env.VITE_ENTRY), /<title>%VITE_APP_TITLE%<\/title>/)
  }
})

test('localized branding stays consistent', async () => {
  for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
    const messages = async name =>
      (await server.ssrLoadModule('/src/locales/lang/' + locale + '/' + name + '.ts')).default
    const theme = await messages('theme')
    const model = await messages('views/model')
    for (const text of [theme.logoDefaultTip, theme.defaultTip, model.modelForm.modeName.tooltip]) {
      assert.match(text, /Kline/)
    }
  }
})

test('default and theme-colored icons and wordmarks carry an accessible Kline title', () => {
  for (const name of ['logo', 'kline-logo']) {
    for (const suffix of ['', '-currentColor']) {
      assert.match(read('src/assets/logo/' + name + suffix + '.svg'), /<title>Kline<\/title>/)
    }
  }
})

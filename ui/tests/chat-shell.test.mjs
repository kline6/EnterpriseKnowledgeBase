// Offline interaction tests. The actual shells and projections are compiled in memory.
// Identity, history data and the model stream are fixtures. Layout is verified separately.
import { test } from 'node:test'
import { compile } from './chat-preview.mjs'
import { JSDOM } from 'jsdom'
import assert from 'node:assert/strict'
const flush = () => new Promise((resolve) => setTimeout(resolve, 50))
async function mount(mode, extra = '') {
  const dom = new JSDOM('<!DOCTYPE html><html><body><div id="app"></div></body></html>', {
    url: 'http://127.0.0.1/?mode=' + mode + extra,
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.matchMedia = () => ({
    matches: mode === 'mobile',
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  })
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  window.HTMLCanvasElement.prototype.getContext = () => null
  Object.assign(window, { TextEncoder, TextDecoder, Request, Response, Headers })
  window.URL.createObjectURL = () => 'blob:offline'
  window.URL.revokeObjectURL = () => {}
  window.eval(js)
  await flush()
  const get = (selector) => window.document.querySelector(selector)
  const click = async (selector) => {
    const el = get(selector)
    assert.ok(el, selector)
    el.click()
    await flush()
  }
  const close = () => {
    window.fixtureApp?.unmount()
    window.close()
  }
  return { get, click, window, close }
}

const { js } = await compile()
test('desktop: history filtering, keyboard reset, selection, rail and new chat', async (ctx) => {
  const { get, click, window, close } = await mount('pc')
  ctx.after(close)
  assert.equal(get('.history-brand strong').textContent, 'Kline')
  const titles = () =>
    Array.from(window.document.querySelectorAll('.history-link'), (el) => el.textContent.trim())
  const initial = titles()
  assert.ok(initial.length > 1)
  const search = get('.history-search input')
  search.value = initial.at(-1)
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  await flush()
  assert.deepEqual(titles(), initial.slice(-1))
  search.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  await flush()
  assert.deepEqual(titles(), initial)
  await click('.history-link')
  assert.equal(get('.chat-pc__toolbar h4').textContent.trim(), initial[0])
  assert.equal(get('.history-link').getAttribute('aria-current'), 'page')
  assert.ok(get('.chat-actions'))
  await click('.pc-collapse')
  assert.equal(get('.pc-collapse').getAttribute('aria-expanded'), 'false')
  assert.ok(get('.history-component.is-compact'))
  await click('.history-expand')
  assert.equal(get('.pc-collapse').getAttribute('aria-expanded'), 'true')
  assert.equal(get('.history-link').getAttribute('aria-current'), 'page')
  await click('.history-new')
  assert.equal(get('.chat-actions'), null)
  assert.equal(
    get('.chat-pc__toolbar h4').textContent.trim(),
    get('.history-new').textContent.trim(),
  )
})

test('history-disabled policy hides the list and search but still permits new chat', async (ctx) => {
  const { get, click, close } = await mount('pc', '&history=hidden')
  ctx.after(close)
  assert.equal(get('.history-link'), null)
  assert.equal(get('.history-search'), null)
  await click('.history-new')
  await click('.pc-collapse')
  assert.equal(get('.history-expand'), null)
})

for (const mode of ['mobile', 'embed']) {
  test(mode + ': custom theme, close, select and reopen current conversation', async (ctx) => {
    const { get, click, window, close } = await mount(mode, '&theme=custom')
    ctx.after(close)
    const expanded = () => get('.history-trigger').getAttribute('aria-expanded')
    assert.equal(get('.chat-' + mode).style.getPropertyValue('--el-color-primary'), '#047857')
    assert.equal(get('.compact-identity strong').textContent, 'Kline')
    assert.equal(expanded(), 'false')
    await click('.history-trigger')
    assert.equal(expanded(), 'true')
    await click('.history-close')
    assert.equal(expanded(), 'false')
    await click('.history-trigger')
    await click('.history-link')
    assert.equal(expanded(), 'false')
    assert.ok(get('.ai-chat__turn'))
    await click('.history-trigger')
    await click('.history-link')
    assert.equal(expanded(), 'false')
    await click('.history-trigger')
    const input = get('.history-search input')
    const escape = () =>
      input.dispatchEvent(
        new window.KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
      )
    input.value = 'not a conversation'
    input.dispatchEvent(new window.Event('input', { bubbles: true }))
    await flush()
    assert.ok(get('.history-empty'))
    escape()
    await flush()
    assert.equal(expanded(), 'true')
    assert.equal(input.value, '')
    escape()
    await flush()
    assert.equal(expanded(), 'false')
  })
}

test('shared view uses the conversation title without navigation or editing controls', async (ctx) => {
  const { get, close } = await mount('share')
  ctx.after(close)
  assert.equal(get('.chat-share__header strong').textContent, 'Kline')
  assert.ok(get('.chat-share__header h4').textContent.trim())
  assert.ok(get('.ai-chat__turn'))
  assert.equal(get('.history-component'), null)
  assert.equal(get('textarea'), null)
})

async function typeDemo(ui, selector, value) {
  const input = ui.get(selector)
  assert.ok(input, selector)
  input.value = value
  input.dispatchEvent(new ui.window.Event('input', { bubbles: true }))
  await flush()
}

async function accountAction(ui, mode, action) {
  if (mode !== 'pc') await ui.click('.history-trigger')
  if (mode === 'mobile') {
    await ui.click('.history-account button.user-info')
    await ui.click('.user-center-drawer .' + (action === 'logout' ? 'logout' : 'reset-password'))
    if (action === 'logout') await ui.click('.el-message-box__btns .el-button--primary')
    return
  }
  await ui.click('.history-account .user-info .el-avatar')
  const label = action === 'logout' ? '退出登录' : '修改密码'
  const item = Array.from(ui.window.document.querySelectorAll('.el-dropdown-menu__item')).find(
    (node) => node.textContent.includes(label),
  )
  assert.ok(item, label)
  item.click()
  await flush()
}

async function loginDemo(ui, value) {
  assert.equal(ui.get('#demo-username').value, 'example')
  await typeDemo(ui, '#demo-login-password', value)
  await ui.click('.demo-login-submit')
}

for (const mode of ['pc', 'mobile', 'embed']) {
  test(
    mode + ': offline logout, password validation, forced re-login and updated demo password',
    async (ctx) => {
      const ui = await mount(mode)
      ctx.after(ui.close)
      const shell = '.chat-' + mode
      const original = 'Kline-Demo-26'
      const replacement = 'Demo-Changed-26'
      await accountAction(ui, mode, 'logout')
      assert.equal(ui.get(shell), null)
      assert.equal(ui.get('.history-link'), null)
      await loginDemo(ui, original)
      assert.ok(ui.get(shell))
      await accountAction(ui, mode, 'password')
      await typeDemo(ui, '#demo-current', 'not-current')
      await typeDemo(ui, '#demo-new', replacement)
      await typeDemo(ui, '#demo-confirmation', replacement)
      await ui.click('.demo-password-submit')
      assert.match(ui.get('.demo-account-form [role=alert]').textContent, /当前示例密码/)
      await typeDemo(ui, '#demo-current', original)
      await typeDemo(ui, '#demo-confirmation', 'different')
      await ui.click('.demo-password-submit')
      assert.match(ui.get('.demo-account-form [role=alert]').textContent, /不一致/)
      await typeDemo(ui, '#demo-confirmation', replacement)
      await ui.click('.demo-password-submit')
      assert.equal(ui.get(shell), null)
      assert.match(ui.get('.demo-account-card [role=status]').textContent, /已更新/)
      await loginDemo(ui, original)
      assert.ok(ui.get('.demo-account-form [role=alert]'))
      assert.equal(ui.get(shell), null)
      await loginDemo(ui, replacement)
      assert.ok(ui.get(shell))
      assert.equal(ui.get('.demo-account-card'), null)
      assert.equal(ui.window.localStorage.length, 0)
      assert.equal(ui.window.sessionStorage.length, 0)
      assert.equal(ui.window.document.cookie, '')
      assert.equal(ui.window.location.search, '?mode=' + mode)
    },
  )
}

test('a fresh preview starts with a new, isolated original demo account', async (ctx) => {
  const ui = await mount('pc')
  ctx.after(ui.close)
  await accountAction(ui, 'pc', 'logout')
  await loginDemo(ui, 'Demo-Changed-26')
  assert.equal(ui.get('.chat-pc'), null)
  await loginDemo(ui, 'Kline-Demo-26')
  assert.ok(ui.get('.chat-pc'))
})

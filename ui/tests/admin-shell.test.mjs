// Exercise the real layout setup functions without a network, account or media-query API.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as vue from 'vue'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'

async function component(file, route = {}, overrides = {}) {
  const filename = 'src/layout/' + file
  const { descriptor, errors } = parse(readFileSync(filename, 'utf8'), { filename })
  assert.deepEqual(errors, [])
  const script = compileScript(descriptor, { id: 'navigation' })
  const template = compileTemplate({
    source: descriptor.template.content,
    id: 'navigation',
    filename,
    compilerOptions: { bindingMetadata: script.bindings },
  })
  assert.deepEqual(template.errors, [])
  const { code } = await transformWithEsbuild(script.content, 'navigation.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const modules = {
    vue,
    'vue-router': { useRoute: () => route, useRouter: () => ({}) },
    '@/locales': { t: (key) => key },
    ...overrides,
  }
  const module = { exports: {} }
  new Function('module', 'exports', 'require', 'window', code)(
    module,
    module.exports,
    (id) => modules[id] ?? {},
    overrides.window,
  )
  const events = []
  return (props = {}) => ({
    events,
    ...module.exports.default.setup(props, { expose() {}, emit: (...args) => events.push(args) }),
  })
}

test('mobile navigation closes on route change and preserves desktop collapse preference', async () => {
  let resize, dispose
  const media = {
    matches: false,
    addEventListener(type, fn) {
      assert.equal(type, 'change')
      resize = fn
    },
    removeEventListener(type, fn) {
      assert.equal(type, 'change')
      assert.equal(fn, resize)
      resize = undefined
    },
  }
  const route = vue.reactive({ fullPath: '/system/user' })
  const setup = await component('layout-template/AdminShell.vue', route, {
    vue: {
      ...vue,
      onMounted: (fn) => fn(),
      onBeforeUnmount: (fn) => {
        dispose = fn
      },
    },
    window: {
      matchMedia: (query) => {
        assert.equal(query, '(max-width: 767px)')
        return media
      },
    },
    '@/stores': () => ({}),
  })
  const scope = vue.effectScope()
  const shell = scope.run(() => setup({ system: true, withSidebar: true }))
  assert.equal(shell.toggleLabel.value, 'common.collapse views.system.title')
  shell.toggleNavigation()
  assert.equal(shell.collapsed.value, true)
  media.matches = true
  resize()
  shell.toggleNavigation()
  assert.equal(shell.drawerOpen.value, true)
  route.fullPath = '/system/role'
  await vue.nextTick()
  assert.equal(shell.drawerOpen.value, false)
  shell.toggleNavigation()
  media.matches = false
  resize()
  assert.equal(shell.drawerOpen.value, false)
  assert.equal(shell.expanded.value, false)
  assert.equal(shell.toggleLabel.value, 'common.expand views.system.title')
  dispose()
  scope.stop()
  assert.equal(resize, undefined)
})

test('menu arrows skip hidden rows, wrap and leave ordinary Tab navigation intact', async () => {
  const setup = await component('components/sidebar/index.vue')
  const { moveFocus, navigation, revealGroup, events } = setup()
  let focused
  const items = ['first', 'hidden', 'last'].map((id) => ({
    dataset: { group: id },
    getAttribute: () => 'menuitem',
    getClientRects: () => (id === 'hidden' ? [] : [{}]),
    focus: () => {
      focused = id
    },
  }))
  const root = { querySelectorAll: () => items }
  function press(key, target) {
    let prevented = false
    moveFocus({
      key,
      target,
      currentTarget: root,
      preventDefault() {
        prevented = true
      },
    })
    assert.equal(prevented, key !== 'Tab')
    return focused
  }
  assert.equal(press('ArrowDown', items[0]), 'last')
  assert.equal(press('ArrowDown', items[2]), 'first')
  assert.equal(press('ArrowUp', items[0]), 'last')
  assert.equal(press('Home', items[2]), 'first')
  assert.equal(press('End', items[0]), 'last')
  assert.equal(press('Tab', items[2]), 'last')
  let opened
  navigation.value = {
    $el: root,
    open: (id) => {
      opened = id
    },
  }
  await revealGroup('first')
  assert.deepEqual(events, [['expand']])
  assert.equal(opened, 'first')
  assert.equal(focused, 'first')
})

test('workspace detail routes highlight their parent, not an unrelated entry', async () => {
  const route = vue.reactive({
    name: 'detail',
    path: '/application/detail',
    meta: { activeMenu: '/application' },
  })
  const setup = await component('layout-header/top-menu/MenuItem.vue', route)
  const { isActive } = setup({ menu: { name: 'application', path: '/application' } })
  assert.equal(isActive.value, true)
  route.meta.activeMenu = '/knowledge'
  assert.equal(isActive.value, false)
  Object.assign(route, { name: 'application', path: '/application', meta: {} })
  assert.equal(isActive.value, true)
})

test('workspace tabs preserve Tab and browser shortcuts while arrow keys reach visible actions', async () => {
  const route = vue.reactive({ fullPath: '/home' })
  const setup = await component('layout-header/top-menu/index.vue', route, {
    vue: { ...vue, onMounted: () => {}, onBeforeUnmount: () => {} },
  })
  const scope = vue.effectScope()
  const { moveFocus, revealSelected, navigation } = scope.run(() => setup())
  let focus, visible = { left: 214, right: 296 }
  const buttons = ['first', 'hidden', 'last'].map((name) => ({
    getClientRects: () => name === 'hidden' ? [] : [{}],
    focus() { focus = name },
  }))
  const nav = {
    scrollLeft: 0,
    querySelectorAll: () => buttons,
    getBoundingClientRect: () => ({ left: 12, right: 260 }),
    querySelector: () => ({ getBoundingClientRect: () => visible }),
  }
  function key(key, index, altKey = false) {
    let prevented = false
    moveFocus({ key, altKey, target: buttons[index], currentTarget: nav, preventDefault() { prevented = true } })
    assert.equal(prevented, !altKey && key !== 'Tab')
    return focus
  }
  assert.equal(key('ArrowRight', 0), 'last')
  assert.equal(key('ArrowLeft', 0), 'last')
  assert.equal(key('Home', 2), 'first')
  assert.equal(key('End', 0), 'last')
  assert.equal(key('Tab', 2), 'last')
  assert.equal(key('ArrowLeft', 2, true), 'last')
  navigation.value = nav
  revealSelected()
  assert.equal(nav.scrollLeft, 36)
  visible = { left: -24, right: 44 }
  route.fullPath = '/knowledge'
  await vue.nextTick()
  assert.equal(nav.scrollLeft, 0)
  assert.equal(focus, 'last', 'route changes must not steal focus')
  scope.stop()
})

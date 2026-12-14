// No deployed accounts. Exercise the real Pinia transitions and password-dialog setup.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { beforeEach, test } from 'node:test'
import * as vue from 'vue'
import { createPinia, defineStore, setActivePinia } from 'pinia'
import { compileScript, parse } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'

async function load(filename, modules) {
  let source = readFileSync(filename, 'utf8')
  if (filename.endsWith('.vue')) {
    const { descriptor, errors } = parse(source, { filename })
    assert.deepEqual(errors, [])
    source = compileScript(descriptor, { id: 'admin-account' }).content
  }
  const { code } = await transformWithEsbuild(source, 'fixture.ts', { format: 'cjs', target: 'es2022' })
  const module = { exports: {} }
  new Function('module', 'exports', 'require', code)(module, module.exports, id => modules[id] ?? {})
  return module.exports.default
}

const useUser = defineStore('test-account', { state: () => ({ userInfo: null, rsaKey: 'fixture' }) })
const calls = []
const useLogin = await load('src/stores/modules/login.ts', {
  pinia: { defineStore },
  './user': useUser,
  '@/api/user/login': { logout: async () => { calls.push('sign-out') } },
})
let login, user, allowed
const memory = new Map()
Object.defineProperty(globalThis, 'localStorage', { value: {
  getItem: key => memory.get(key) ?? null,
  removeItem: key => memory.delete(key),
} })
const dialog = await load('src/layout/layout-header/avatar/ResetPassword.vue', {
  vue,
  '@/stores': () => ({ user, login }),
  '@/locales': { t: key => key },
  '@/utils/message': { MsgSuccess: () => {}, MsgError: () => {} },
  'vue-router': { useRouter: () => ({ replace: route => {
    assert.equal(login.getToken(), null, 'clear session before redirect')
    calls.push(route.name)
  } }) },
  jsencrypt: class {
    setPublicKey() {}
    encrypt() { return 'fixture-encrypted-form' }
  },
  '@/api/user/user': { resetCurrentPassword: async payload => {
    assert.deepEqual(payload, { encryptedData: 'fixture-encrypted-form' })
    calls.push('change')
    if (!allowed) throw { code: 400 }
    return { code: 200, data: true }
  } },
})

beforeEach(() => {
  calls.length = 0
  allowed = true
  setActivePinia(createPinia())
  user = useUser()
  login = useLogin()
  user.userInfo = { id: 'local-user' }
  login.token = 'fixture'
  memory.set('token', 'fixture')
  memory.set('userInfo', 'test account')
})

function open(emitConfirm = false) {
  const page = dialog.setup({ emitConfirm }, {
    expose() {},
    emit: name => calls.push(name),
  })
  page.open()
  page.resetPasswordFormRef1.value = { validate: async () => true }
  return page
}

test('normal sign-out still asks the server and clears both stores', async () => {
  await login.logout()
  assert.deepEqual(calls, ['sign-out'])
  assert.equal(memory.size, 0)
  assert.equal(user.userInfo, null)
  assert.equal(login.getToken(), null)
})

test('password change returns to login once without a second sign-out', async () => {
  const page = open()
  await Promise.all([page.resetPassword(), page.resetPassword()])
  await vue.nextTick()
  assert.deepEqual(calls, ['change', 'login'])
  assert.equal(memory.size, 0)
  assert.equal(user.userInfo, null)
  assert.equal(page.resetPasswordDialog.value, false)
})

test('failed changes allow correction; chat confirmation does not touch the admin session', async () => {
  allowed = false
  const page = open()
  await page.resetPassword()
  assert.equal(page.resetPasswordDialog.value, true)
  assert.equal(page.loading.value, false)
  await open(true).resetPassword()
  assert.deepEqual(calls, ['change', 'confirm'])
  assert.equal(login.getToken(), 'fixture')
  assert.equal(user.userInfo.id, 'local-user')
})

// Run from ui/: node --test tests/chat-composer.test.mjs
// Real Vue/Element Plus components in jsdom. Uploads, microphone, Markdown,
// citations and the assistant transport stay local, deterministic doubles.
import assert from 'node:assert/strict'
import { after, afterEach, test } from 'node:test'
import { readFileSync } from 'node:fs'
import { JSDOM } from 'jsdom'
import mitt from 'mitt'

const dom = new JSDOM('<div id="app"></div>', {
  url: 'http://127.0.0.1/chat',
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
  'HTMLTextAreaElement',
  'MutationObserver',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
  'localStorage',
  'navigator',
  'Event',
  'FocusEvent',
  'MouseEvent',
  'KeyboardEvent',
  'CustomEvent',
  'File',
  'Blob',
  'FormData',
])
  Object.defineProperty(globalThis, name, { configurable: true, value: dom.window[name] })
window.ResizeObserver = globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const vue = await import('vue')
const { compileScript, parse } = await import('vue/compiler-sfc')
const { transformWithEsbuild } = await import('vite')
const { default: ElementPlus } = await import('element-plus')
const { h, nextTick, reactive } = vue
const route = { query: {} }
const bus = mitt()
const t = (key) => key
const warnings = []
const api = { postUploadFile: async (file) => ({ data: '/synthetic/' + file.name }) }
const icon = () => h('i')
let recorderClosed = 0
class FakeRecorder {
  open(done) {
    done()
  }
  close() {
    recorderClosed++
  }
  start() {}
  stop(done) {
    done(new Blob(['fixture']), 1)
  }
}

const modules = {
  vue,
  'vue-router': { useRoute: () => route, useRouter: () => ({}) },
  'recorder-core': FakeRecorder,
  '@/bus': bus,
  '@/api/chat/chat': api,
  '@/api/application/application': api,
  '@/utils/array': { getAttrsArray: (rows, key) => rows.map((row) => row[key]) },
  '@/utils/common': { getImgUrl: () => '/synthetic/file.svg' },
  '@/utils/message': { MsgWarning: (msg) => warnings.push(msg) },
  '@/locales': { t },
  '@/workflow/icons/utils': { iconComponent: () => icon },
  '@/components/markdown/MdRenderer.vue': {
    props: ['source', 'sendMessage'],
    render() {
      return h('article', { onClick: () => this.sendMessage?.('continue', 'old') }, this.source)
    },
  },
  '@/components/ai-chat/component/knowledge-source-component/index.vue': {
    emits: ['openParagraph'],
    render() {
      return h(
        'button',
        {
          id: 'citation',
          onClick: () => this.$emit('openParagraph'),
        },
        'source',
      )
    },
  },
  '@/components/ai-chat/component/operation-button/index.vue': {
    props: ['chatRecord', 'regenerationChart'],
    render() {
      return h(
        'button',
        {
          id: 'retry',
          onClick: () => this.regenerationChart(this.chatRecord),
        },
        'retry',
      )
    },
  },
}

async function component(name) {
  const file = 'src/components/ai-chat/component/' + name + '/index.vue'
  const { descriptor, errors } = parse(readFileSync(file, 'utf8'), { filename: file })
  assert.deepEqual(errors, [])
  const source = compileScript(descriptor, { id: name, inlineTemplate: true }).content
  const { code } = await transformWithEsbuild(source, 'fixture.ts', {
    format: 'cjs',
    target: 'es2022',
    define: { 'import.meta.url': JSON.stringify('http://127.0.0.1/chat') },
  })
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', code)(mod, mod.exports, (id) => modules[id] ?? {})
  return mod.exports.default
}

const ChatInput = await component('chat-input-operate')
const Question = await component('question-content')
const Welcome = await component('prologue-content')
const Answer = await component('answer-content')
const flush = async () => {
  await nextTick()
  await new Promise((resolve) => setImmediate(resolve))
  await nextTick()
}
const find = (selector) => document.querySelector(selector)
let app
let sent = []
const send = async (...args) => {
  sent.push(args)
  return true
}
const profile = { id: 'demo', name: 'Kline', show_avatar: false, show_user_avatar: false }
async function mount(comp = ChatInput, extra = {}) {
  const props = reactive({
    type: 'ai-chat',
    sendMessage: send,
    ...(comp === ChatInput
      ? {
          applicationDetails: profile,
          isMobile: false,
          loading: false,
          chatId: 'fixture',
          validate: async () => true,
          openChatId: async () => 'fixture',
        }
      : { application: profile, chatManagement: {} }),
    ...extra,
  })
  app = vue.createApp({ render: () => h(comp, props) })
  app.use(ElementPlus)
  app.config.globalProperties.$t = t
  for (const name of [
    'AutoTooltip',
    'AppIcon',
    'LogoIcon',
    'SendIcon',
    'Close',
    'Download',
    'Microphone',
    'CircleCloseFilled',
    'Paperclip',
  ])
    app.component(name, icon)
  app.mount('#app')
  await flush()
  return props
}

async function input(text) {
  const textarea = find('textarea')
  textarea.value = text
  textarea.dispatchEvent(new Event('input', { bubbles: true }))
  await flush()
  return textarea
}
function enter(opts = {}) {
  const event = new KeyboardEvent('keydown', {
    bubbles: true,
    cancelable: true,
    key: 'Enter',
    ...opts,
  })
  find('textarea').dispatchEvent(event)
  return event.defaultPrevented
}
function drop(...names) {
  const event = new Event('drop', { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'dataTransfer', {
    value: { files: names.map((name) => new File(['demo'], name)) },
  })
  find('.ai-chat__operate').dispatchEvent(event)
}
afterEach(() => {
  app?.unmount()
  app = undefined
  sent = []
  warnings.length = 0
  route.query = {}
  bus.all.clear()
})
after(() => dom.window.close())

test('IME and Shift+Enter stay native; desktop Enter sends once and clears accepted input', async () => {
  await mount()
  const box = await input('  example  ')
  assert.equal(enter({ isComposing: true }), false)
  assert.equal(enter({ shiftKey: true }), false)
  assert.equal(sent.length, 0)
  assert.equal(enter(), true)
  enter({ repeat: true })
  await flush()
  assert.equal(sent.length, 1)
  assert.equal(sent[0][0], 'example')
  assert.equal(box.value, '')
})

test('mobile Enter creates no sends; the accessible send button submits', async () => {
  route.query.mode = 'mobile'
  await mount(ChatInput, { isMobile: true })
  await input('phone')
  assert.equal(enter(), false)
  assert.equal(sent.length, 0)
  find('button[aria-label="aiChat.operation.send"]').click()
  await flush()
  assert.equal(sent[0][0], 'phone')
})

test('rejected form and slow accepts preserve unsent text and suppress double clicks', async () => {
  const props = await mount(ChatInput, { sendMessage: async () => false })
  const box = await input('original')
  enter()
  await flush()
  assert.equal(box.value, 'original')
  let finish
  props.sendMessage = (text) =>
    new Promise((resolve) => {
      sent.push(text)
      finish = resolve
    })
  await flush()
  enter()
  enter()
  await flush()
  assert.deepEqual(sent, ['original'])
  await input('next draft')
  finish(true)
  await flush()
  assert.equal(box.value, 'next draft')
})

test('streaming keeps drafts editable; stop is routed through the existing chat event', async () => {
  const props = await mount(ChatInput, { loading: true })
  let stops = 0
  bus.on('chat:stop', () => stops++)
  const box = await input('next question')
  enter()
  assert.equal(find('.sent-button'), null)
  find('button[aria-label="aiChat.operation.stopChat"]').click()
  assert.equal(stops, 1)
  props.loading = false
  await flush()
  assert.equal(box.value, 'next question')
  assert.equal(sent.length, 0)
  assert.equal(find('.sent-button').disabled, false)
})

test('a failed upload does not wedge sending; remove and send keep only the chosen file', async () => {
  const original = api.postUploadFile
  try {
    api.postUploadFile = async (file) => {
      if (file.name === 'bad.txt') throw new Error('synthetic failure')
      return original(file)
    }
    await mount(ChatInput, {
      applicationDetails: {
        ...profile,
        file_upload_enable: true,
        file_upload_setting: { maxFiles: 3, fileLimit: 10, document: true },
      },
    })
    assert.equal(find('.el-upload[role="button"] button'), null)
    assert.ok(find('.el-upload[role="button"] .attachment-label'))
    drop('bad.txt', 'keep.txt', 'remove.txt')
    await flush()
    assert.deepEqual(warnings, ['aiChat.uploadFile.errorMessage'])
    assert.equal(document.querySelectorAll('.delete-icon').length, 2)
    find('button[aria-label="common.remove remove.txt"]').click()
    await flush()
    find('.sent-button').click()
    await flush()
    assert.deepEqual(
      sent[0][1].document_list.map((x) => x.name),
      ['keep.txt'],
    )
    assert.equal(find('.delete-icon'), null)
  } finally {
    api.postUploadFile = original
  }
})

test('voice mode starts and releases the recorder and chat-input handler on unmount', async () => {
  recorderClosed = 0
  await mount(ChatInput, { applicationDetails: { ...profile, stt_model_enable: true } })
  find('button[aria-label="aiChat.operation.record"]').click()
  await flush()
  assert.ok(find('[aria-label="aiChat.operation.stopRecording"]'))
  app.unmount()
  app = undefined
  assert.equal(recorderClosed, 1)
  assert.equal(bus.all.get('chat-input')?.length ?? 0, 0)
})

test('editing waits for acceptance; cancelled validation keeps prior answer and attachments', async () => {
  const record = reactive({
    problem_text: 'before',
    answer_text_list: [['prior']],
    record_id: 'fixture',
    write_ed: true,
    upload_meta: { document_list: [{ name: 'source.txt', url: '/synthetic' }] },
  })
  const props = await mount(Question, {
    chatRecord: record,
    isLast: true,
    sendMessage: async () => false,
  })
  find('button[aria-label="common.edit"]').click()
  await flush()
  await input('after')
  enter({ isComposing: true })
  enter()
  await flush()
  assert.equal(record.problem_text, 'before')
  assert.deepEqual(record.answer_text_list, [['prior']])
  assert.equal(record.write_ed, true)
  props.sendMessage = send
  await flush()
  enter()
  await flush()
  assert.equal(record.problem_text, 'after')
  assert.equal(record.write_ed, false)
  assert.deepEqual(record.answer_text_list, [[]])
  assert.equal(sent[0][1].document_list[0].name, 'source.txt')
})

test('answers keep stop statuses, citation events and retry with previous media', async () => {
  let opened = 0
  const record = reactive({
    id: 'preview',
    problem_text: 'why',
    write_ed: true,
    answer_text_list: [[]],
    is_stop: true,
    upload_meta: { image_list: [{ name: 'example.png' }] },
  })
  await mount(Answer, { chatRecord: record, loading: false, onOpenParagraph: () => opened++ })
  assert.equal(find('[role="status"]').textContent.trim(), 'aiChat.tip.stopAnswer')
  record.is_stop = false
  record.answer_text_list = ['one', [{ content: 'two' }]]
  await flush()
  assert.equal(document.querySelectorAll('article').length, 2)
  assert.equal(document.querySelectorAll('#citation').length, 1)
  find('#citation').click()
  assert.equal(opened, 1)
  find('#retry').click()
  await flush()
  assert.equal(sent[0][1].re_chat, true)
  assert.equal(sent[0][1].image_list[0].name, 'example.png')
})

test('a denied form continuation leaves the previous answer and replay state intact', async () => {
  const record = reactive({ id: 'fixture', write_ed: true, answer_text_list: ['original'] })
  const calls = []
  const props = await mount(Answer, {
    chatRecord: record,
    loading: false,
    sendMessage: async () => false,
    chatManagement: {
      open: (id) => calls.push('open:' + id),
      write: (id) => calls.push('write:' + id),
    },
  })
  find('article').click()
  await flush()
  assert.deepEqual(record.answer_text_list, ['original'])
  assert.deepEqual(calls, [])
  props.sendMessage = send
  await flush()
  find('article').click()
  await flush()
  assert.deepEqual(record.answer_text_list, ['original', []])
  assert.deepEqual(calls, ['open:fixture', 'write:fixture'])
})

test('new chat highlights short greetings but keeps rich prompts on the original Markdown renderer', async () => {
  const props = await mount(Welcome, {
    available: true,
    initial: true,
    application: { ...profile, prologue: 'Welcome' },
  })
  assert.equal(find('.chat-intro h2').textContent, 'Welcome')
  props.application = { ...profile, prologue: 'Welcome\n- Quick prompt' }
  await flush()
  assert.equal(find('.chat-intro'), null)
  assert.match(find('article').textContent, /<quick_question>Quick prompt<\/quick_question>/)
  props.initial = false
  props.application = { ...profile, prologue: 'Welcome' }
  await flush()
  assert.equal(find('.chat-intro'), null)
  assert.equal(find('article').textContent, 'Welcome')
})

// Offline replay of the real UI components, network decoder and display queue.
// No model calls. Parser transports and the app event bus are test doubles.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { setTimeout as sleep } from 'node:timers/promises'
import * as vue from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'

async function load(filename, modules = {}) {
  let contents = readFileSync(filename, 'utf8')
  if (filename.endsWith('.vue')) {
    const { descriptor, errors } = parse(contents, { filename })
    assert.deepEqual(errors, [])
    contents = compileScript(descriptor, { id: 'rag-tests' }).content
  }
  const { code } = await transformWithEsbuild(contents, 'rag.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', code)(mod, mod.exports, (id) => modules[id] ?? {})
  return mod.exports
}

const { ChatManagement } = await load('src/api/type/application.ts', { '@/bus': { emit() {} } })
const { getWrite } = await load('src/utils/chat.ts', {
  '@/api/type/application': { ChatManagement },
  '@/locales': { t: () => 'No response' },
})

function trace(t) {
  const chat = { id: t.name, answer_text: '', answer_text_list: [[]] }
  const loading = { value: false }
  const writer = ChatManagement
  writer.addChatRecord(chat, 1, loading)
  writer.write(chat.id)
  t.after(() => {
    writer.stop(chat.id)
    delete writer.chatMessageContainer[chat.id]
  })
  const run = async (text, stream = true) => {
    const bytes = new TextEncoder().encode(text)
    let i = 0
    const reader = {
      read: async () =>
        i < bytes.length ? { done: false, value: bytes.slice(i, ++i) } : { done: true },
    }
    await getWrite(chat, reader, stream)()
  }
  const drain = async () => {
    for (let n = 0; !chat.write_ed && n < 100; n++) await sleep(3)
    assert.equal(chat.write_ed, true)
    assert.equal(loading.value, false)
  }
  return { chat, run, loading, drain }
}

test('bytewise CRLF SSE preserves Unicode, event boundaries and record IDs', async (t) => {
  const { chat, run, drain } = trace(t)
  await run(
    ': heartbeat\r\n\r\ndata: {"chat_id":"test","chat_record_id":"record","content":"月球🌙"}\r\n\r\ndata: {"is_end":true}\r\n\r\n',
  )
  await drain()
  assert.equal(chat.answer_text, '月球🌙')
  assert.equal(chat.record_id, 'record')
  assert.equal(chat.chat_id, 'test')
})

test('terminal failure appends only the error delta, keeping the partial response', async (t) => {
  const { chat, run, drain } = trace(t)
  await run(
    'data: {"content":"partial"}\n\ndata: {"is_end":true,"node_is_end":true,"code":500,"error":true,"content":" [stopped]"}\n\n',
  )
  await drain()
  assert.equal(chat.status, 500)
  assert.equal(chat.answer_text, 'partial [stopped]')
})

test('empty terminal failure emits a translated fallback even without a trailing newline', async (t) => {
  const { chat, run, drain } = trace(t)
  await run('data: {"is_end":true,"error":true}')
  await drain()
  assert.equal(chat.status, 500)
  assert.equal(chat.answer_text, 'No response')
})

test('stop pauses display, continue drains the same buffered answer without a second send', async (t) => {
  const { chat, run, drain, loading } = trace(t)
  ChatManagement.stop(chat.id)
  await run('data: {"content":"ab"}\n\ndata: {"content":"cd"}\n\ndata: {"is_end":true}\n\n')
  assert.equal(chat.is_stop, true)
  assert.equal(loading.value, false)
  assert.equal(chat.answer_text, '')
  ChatManagement.write(chat.id)
  await drain()
  assert.equal(chat.answer_text, 'abcd')
})

test('non-stream JSON tolerates split multibyte code points', async (t) => {
  const { chat, run, drain } = trace(t)
  await run('{"code":200,"content":"知识库"}', false)
  await drain()
  assert.equal(chat.answer_text_list[0][0].content, '知识库')
})

const preview = await load('src/views/document/upload/preview.ts')

test('same-page OCR variants are review hints only and clear when the preview is corrected', () => {
  const first = '南湖工业学校技术服务中心'
  const second = '南湖工业学较技术服务中心'
  const make = (page, content) => ({ title: 'PDF p. ' + page + ' (OCR)', content })
  const warnings = ['ocr_applied']
  const scan = { name: 'a.pdf', warnings, ocr: { pages: [1, 2] }, content: [
    make(1, first), make(1, second + '。' + second), make(2, second),
  ] }
  const variants = () => preview.previewNotices([scan]).filter((n) => n.key === 'ocrVariants')
  assert.deepEqual(variants().map((n) => n.ocr.variants), [['1: 工业学校技术服 / 工业学较技术服']])
  assert.equal(variants()[0].blocking, false)
  assert.equal(scan.content[1].content, second + '。' + second)
  scan.content[1] = make(1, first)
  assert.deepEqual(variants(), [])
  scan.content[1] = { title: 'PDF p. 1 (native)', content: second }
  assert.deepEqual(variants(), [])
  scan.content[1] = make(1, '南湖工业学校2026年')
  assert.deepEqual(variants(), [])
})

test('the document menu checks the PDF and waits for confirmed changes before switching versions', async () => {
  const store = {
    saveDocumentsType(type) { this.documentsType = type },
    saveDocumentsFile(rows) { this.documentsFiles = rows },
  }
  const errors = []
  const routes = []
  let source = new Blob(['{"message":"not a PDF"}'], { type: 'application/json' })
  let change
  const { default: component } = await load('src/views/document/index.vue', {
    vue: { ...vue, onMounted() {}, onBeforeUnmount() {} },
    'element-plus': { genFileId: () => 1 },
    'vue-router': {
      useRoute: () => ({ params: { id: 'kb', folderId: 'root', type: '0' }, path: '/knowledge/kb/root/0/document' }),
      useRouter: () => ({ async push(route) { routes.push(route) } }),
      onBeforeRouteUpdate() {}, onBeforeRouteLeave() {},
    },
    '@/stores': () => ({ knowledge: store, user: {}, common: {} }),
    '@/utils/message': { MsgSuccess() {}, MsgError(error) { errors.push(error) } },
    '@/locales': { t: (key) => key },
    '@/utils/dynamics-api/shared-api': {
      loadSharedApi: () => ({
        getSourceBlob: async (kb, doc) => {
          assert.deepEqual([kb, doc], ['kb', 'old'])
          return source
        },
        putDocument() { return new Promise((resolve, reject) => { change = { resolve, reject } }) },
      }),
    },
  })
  const state = component.setup({}, { expose() {} })
  const row = { id: 'old', name: 'old.pdf', is_active: true }
  await state.reparseDocument(row)
  assert.equal(errors.length, 1)
  assert.equal(routes.length, 0)
  source = new Blob(['%PDF-1.7\nexample'], { type: 'application/pdf' })
  await state.reparseDocument(row)
  assert.deepEqual(routes, [{ path: '/knowledge/document/upload/root/0', query: { id: 'kb' } }])
  assert.equal(store.documentsType, 'pdf-reparse')
  assert.equal(await store.documentsFiles[0].raw.text(), await source.text())
  state.documentData.value = [row]
  const failed = state.changeState(row)
  change.reject(new Error('offline'))
  assert.equal(await failed, false)
  assert.equal(state.documentData.value[0].is_active, true)
  const ok = state.changeState(row)
  change.resolve({ data: { ...row, is_active: false } })
  assert.equal(await ok, true)
  assert.equal(state.documentData.value[0].is_active, false)
})

test('reparse opens the existing PDF in the editable preview and submits only a disabled copy', async () => {
  const store = {
    documentsType: 'pdf-reparse', documentsFiles: [{ name: 'scan.pdf', raw: {} }],
    saveDocumentsFile(rows) { this.documentsFiles = rows },
    saveDocumentsType(type) { this.documentsType = type },
  }
  const calls = []
  let committed = false
  const { default: component } = await load('src/views/document/UploadDocument.vue', {
    vue: { ...vue, onUnmounted() {} },
    'vue-router': {
      useRoute: () => ({ query: { id: 'qa' }, params: { folderId: 'root', type: 0 }, path: '/knowledge/document/upload/root/0' }),
      useRouter: () => ({ push() {} }),
    },
    '@/stores': () => ({ knowledge: store }),
    '@/utils/message': { MsgSuccess() {} },
    '@/locales': { t: (key) => key },
    '@/utils/dynamics-api/shared-api': {
      loadSharedApi: () => ({ putMulDocument: async (...args) => { calls.push(args); return { data: [{ is_active: false }] } } }),
    },
  })
  const state = component.setup({}, { expose() {} })
  assert.equal(state.active.value, 1)
  assert.equal(state.hasPdf.value, true)
  state.SetRulesRef.value = {
    canImport: false, checkedConnect: false,
    beginCommit: () => (success) => { committed = success },
    paragraphList: [{ name: 'scan.pdf', source_file_id: 'new-source', content: [
      { title: 'PDF p. 1 (OCR)', content: '校正后的正文', problem_list: [{ content: 'q' }] },
    ] }],
  }
  await state.submit()
  assert.equal(calls.length, 0)
  state.SetRulesRef.value.canImport = true
  await state.submit()
  assert.equal(calls.length, 1)
  assert.equal(calls[0][0], 'qa')
  const [copy] = calls[0][1]
  assert.equal(copy.is_active, false)
  assert.equal(copy.source_file_id, 'new-source')
  assert.notEqual(copy.name, 'scan.pdf')
  assert.deepEqual(copy.paragraphs, [{ title: 'PDF p. 1 (OCR)', content: '校正后的正文' }])
  assert.equal(committed, true)
  assert.deepEqual(store.documentsFiles, [])
})

test('OCR, blank, malformed and mixed files do not silently become success', () => {
  const data = [
    { name: 'scan.pdf', content: [], warnings: ['ocr_required'] },
    { name: 'mixed.pdf', content: [{ content: 'readable' }], warnings: ['ocr_required'] },
    { name: 'bad.pdf', content: [], warnings: ['pdf_parse_failed'] },
    { name: 'blank.txt', content: [{ content: '   ' }] },
    { name: 'ok.md', content: [{ content: 'ok' }] },
  ]
  const notices = preview.previewNotices(data)
  assert.deepEqual(
    notices.map((n) => [n.name, n.key, n.blocking]),
    [
      ['scan.pdf', 'ocrRequired', true],
      ['mixed.pdf', 'ocrRequired', false],
      ['bad.pdf', 'parseFailed', true],
      ['blank.txt', 'emptyPreview', true],
    ],
  )
  for (const lang of ['zh-CN', 'zh-Hant', 'en-US']) {
    const file = readFileSync('src/locales/lang/' + lang + '/views/document.ts', 'utf8')
    for (const k of [
      'emptyPreview',
      'ocrRequired',
      'parseFailed',
      'partialPreview',
      'retryUpload',
      'submitFailed',
    ])
      assert.ok(file.includes(k + ':'))
  }
})

test('a failed reparse clears a stale preview and cannot be submitted', async () => {
  let error = false
  const { default: component } = await load('src/views/document/upload/SetRules.vue', {
    vue: { ...vue, onMounted() {}, onBeforeUnmount() {} },
    'vue-router': {
      useRoute: () => ({ query: { id: 'qa' }, path: '/knowledge/document/upload/default/0' }),
    },
    '@/stores': () => ({ knowledge: { documentsFiles: [] } }),
    './preview': preview,
    '@/utils/dynamics-api/shared-api': {
      loadSharedApi: () => ({
        async postSplitDocument() {
          if (error) throw new Error('offline')
          return { data: [{ name: 'source.md', content: [{ content: 'paragraph' }] }] }
        },
      }),
    },
  })
  const state = component.setup({}, { expose() {} })
  await state.splitDocument()
  assert.equal(state.canImport.value, true)
  error = true
  const next = state.splitDocument()
  assert.equal(state.canImport.value, false)
  await next
  assert.equal(state.loading.value, false)
  assert.equal(state.canImport.value, false)
  assert.deepEqual(state.paragraphList.value, [])
  assert.equal(state.notices.value[0].key, 'parseFailed')
})

test('historical source metadata is normalized without collapsing distinct same-name uploads', async () => {
  const { sourceMeta, uniqueDocuments } = await load(
    'src/components/ai-chat/component/knowledge-source-component/sources.ts',
  )
  const first = Object.freeze({
    document_name: 'report.md',
    document_id: 'a',
    meta: '{"source_file_id":"first"}',
  })
  const second = {
    document_name: 'report.md',
    document_id: 'b',
    meta: { source_file_id: 'second' },
  }
  const list = uniqueDocuments([first, first, second, { document_name: null }])
  assert.deepEqual(
    list.map((item) => item.meta.source_file_id),
    ['first', 'second'],
  )
  assert.equal(typeof first.meta, 'string')
  assert.deepEqual(sourceMeta('unfinished'), {})
  assert.deepEqual(sourceMeta(null), {})
})

test('layout, numeric and OCR cautions remain distinct without blocking readable text', () => {
  const rows = preview.previewNotices([
    {
      name: 'units.pdf',
      content: [{ content: 'body' }],
      warnings: ['pdf_layout_review', 'pdf_numeric_review', 'ocr_required', 'pdf_numeric_review'],
    },
  ])
  assert.deepEqual(
    rows.map((r) => r.key),
    ['layoutReview', 'numericReview', 'ocrRequired'],
  )
  assert.ok(rows.every((r) => !r.blocking))
  for (const lang of ['zh-CN', 'zh-Hant', 'en-US']) {
    const root = 'src/locales/lang/' + lang
    const doc = readFileSync(root + '/views/document.ts', 'utf8')
    for (const key of [
      'numericReview',
      'layoutReview',
      'localSelection',
      'readyToParse',
      'discardFailed',
    ])
      assert.ok(doc.includes(key + ':'))
    assert.ok(readFileSync(root + '/ai-chat.ts', 'utf8').includes('viewEvidence:'))
  }
})

test('date-only answer links to exact stored dates, not neighboring dates or invented references', async () => {
  const { datedEvidence } = await load(
    'src/components/ai-chat/component/knowledge-source-component/sources.ts',
  )
  const first = { content: 'Saturn encounter: 1981-08-25' }
  const other = { content: 'Saturn encounter: 1981-08-250' }
  const record = { answer_text: '1981年8月25日。', paragraph_list: [other, first] }
  assert.deepEqual(datedEvidence(record), { date: '1981-08-25', paragraphs: [first] })
  assert.equal(datedEvidence({ ...record, answer_text: '1981-08-20' }), undefined)
  assert.equal(
    datedEvidence({
      ...record,
      answer_text: '1981-02-31',
      paragraph_list: [{ title: '1981-02-31' }],
    }),
    undefined,
  )
  assert.equal(datedEvidence({ ...record, answer_text: 'See NASA 1981-08-25' }), undefined)
  assert.equal(datedEvidence({ ...record, paragraph_list: [] }), undefined)
  assert.equal(
    datedEvidence({ answer_text_list: [[{ content: '1981-08-25' }]], paragraph_list: [first] })
      .paragraphs[0],
    first,
  )
})

const makePair = (n) => ({
  source_file_id: '00000000-0000-4000-b000-' + String(n).padStart(12, '0'),
  preview_id: '00000000-0000-4000-a000-' + String(n).padStart(12, '0'),
})
const fixtureData = (n) => ({
  ...makePair(n),
  name: 'example.md',
  content: [{ content: 'sample' }],
})

async function mountSplit(transport, locales = {}, props = {}) {
  let unmount
  const { default: component } = await load('src/views/document/upload/SetRules.vue', {
    vue: {
      ...vue,
      onMounted() {},
      onBeforeUnmount(fn) {
        unmount = fn
      },
    },
    'vue-router': {
      useRoute: () => ({ query: { id: 'qa' }, path: '/knowledge/document/upload/default/0' }),
    },
    '@/stores': () => ({ knowledge: { documentsFiles: [] } }),
    './preview': preview,
    '@/utils/dynamics-api/shared-api': { loadSharedApi: () => transport },
    '@/locales': locales,
  })
  const state = component.setup(props, { expose() {} })
  return { state, unmount }
}

test('one split per attempt; replacing, cancelling and repeating do not touch a successful commit', async () => {
  let n = 0
  const events = []
  const transport = {
    async postSplitDocument() {
      events.push('split')
      const d = fixtureData(++n)
      return { data: [d, d] }
    },
    async discardDocumentPreview(id, { previews }) {
      assert.equal(id, 'qa')
      events.push(previews)
    },
  }
  const first = await mountSplit(transport)
  await first.state.splitDocument()
  await first.state.splitDocument()
  first.unmount()
  const second = await mountSplit(transport)
  await second.state.splitDocument()
  const finish = second.state.beginCommit()
  assert.equal(second.state.canImport.value, false)
  second.unmount()
  finish(true)
  assert.deepEqual(events, ['split', [makePair(1)], 'split', [makePair(2)], 'split'])
})

test('a failed submission stays retryable and a failed discard must be retried before replacing', async () => {
  let n = 0
  const releases = []
  const { state, unmount } = await mountSplit({
    async postSplitDocument() {
      return { data: [fixtureData(++n)] }
    },
    async discardDocumentPreview(_, data) {
      releases.push(data)
      if (releases.length === 1) throw new Error('offline')
    },
  })
  await state.splitDocument()
  const finish = state.beginCommit()
  finish(false)
  assert.equal(state.canImport.value, true)
  assert.equal(releases.length, 0)
  await state.splitDocument()
  assert.equal(n, 1)
  assert.equal(state.notices.value[0].key, 'discardFailed')
  await state.splitDocument()
  assert.equal(n, 2)
  assert.deepEqual(releases[0], releases[1])
  const complete = state.beginCommit()
  unmount()
  assert.equal(releases.length, 2)
  complete(false)
  assert.deepEqual(releases.at(-1), { previews: [makePair(2)] })
})

test('late preview is released in bounded batches, without inferring IDs from incomplete metadata', async () => {
  let done
  const promise = new Promise((ok) => {
    done = ok
  })
  const calls = []
  const { state, unmount } = await mountSplit({
    postSplitDocument: () => promise,
    async discardDocumentPreview(id, { previews }) {
      calls.push(previews)
    },
  })
  const pending = state.splitDocument()
  await sleep(0)
  unmount()
  const entries = Array.from({ length: 201 }, (_, i) => fixtureData(i))
  done({
    data: [
      ...entries,
      entries[0],
      { source_file_id: makePair(210).source_file_id },
      { preview_id: 'not-a-pair' },
    ],
  })
  await pending
  assert.deepEqual(
    calls.map((p) => p.length),
    [100, 100, 1],
  )
  assert.deepEqual(state.paragraphList.value, [])
})

test('select, remove or reset an ordinary file locally without creating an upload copy', async () => {
  const files = []
  const { default: component } = await load('src/views/document/upload/UploadComponent.vue', {
    vue: { ...vue, onMounted() {}, onUnmounted() {} },
    'vue-router': {
      useRoute: () => ({ query: { id: 'qa' }, path: '/knowledge/document/upload/default/0' }),
    },
    '@/utils/common': { isRightType: () => true },
    '@/stores': () => ({
      knowledge: { saveDocumentsFile: (list) => files.push(list), saveDocumentsType() {} },
    }),
    '@/locales': { t: (key) => key },
  })
  const state = component.setup({}, { expose() {} })
  const item = { uid: 1, size: 4, name: 'test.md', raw: new Blob(['test']) }
  state.fileHandleChange(item, [item])
  await vue.nextTick()
  assert.equal(files.at(-1).length, 1)
  assert.equal(state.successCount.value, 1)
  assert.equal(state.uploadingCount.value, 0)
  state.deleteFile(files.at(-1)[0])
  await vue.nextTick()
  assert.equal(files.at(-1).length, 0)
  state.fileHandleChange(item, [item])
  state.radioChange()
  await vue.nextTick()
  assert.equal(state.form.value.fileList.length, 0)
})

const scanned = (overrides = {}) => ({
  ...fixtureData(7),
  name: 'scan.pdf',
  warnings: ['ocr_applied'],
  ocr: { pages: [1], skipped_pages: [], language: 'eng+chi_sim' },
  ...overrides,
})

test('OCR notice preserves one-based page gaps and does not fabricate a full page range', () => {
  const [row] = preview.previewNotices([
    scanned({ ocr: { pages: [7, 1, 2, 2, 0, -2, 6, 4, '3'], language: 'eng' } }),
  ])
  assert.equal(row.key, 'ocrApplied')
  assert.equal(row.ocr.pages, '1–2, 4, 6–7')
  assert.equal(row.ocr.skipped, '')
  assert.deepEqual(row.ocr.languages, ['eng'])
  assert.equal(row.blocking, false)
  assert.deepEqual(preview.previewNotices([fixtureData(1)]), [])
})

test('OCR status cannot turn missing text or a scan image reference into an importable success', () => {
  for (const content of [[], [{ content: '\n  ' }], [{ content: '![scan](./oss/file/fixture)' }]]) {
    const rows = preview.previewNotices([scanned({ content })])
    assert.ok(rows.some((row) => row.blocking))
    assert.ok(rows.every((row) => row.key !== 'ocrApplied'))
  }
  const [unknown] = preview.previewNotices([scanned({ ocr: {} })])
  assert.notEqual(unknown.key, 'ocrApplied')
})

test('OCR reasons are not generic or contradictory when no text was read', () => {
  for (const [reason, key] of [
    ['ocr_unavailable', 'ocrUnavailable'],
    ['ocr_limit', 'ocrLimit'],
    ['ocr_failed', 'ocrFailed'],
  ]) {
    const rows = preview.previewNotices([
      scanned({
        content: [],
        warnings: ['ocr_required', reason, reason],
        ocr: { pages: [], skipped_pages: [1, 2], language: '' },
      }),
    ])
    assert.equal(rows.length, 1)
    assert.equal(rows[0].key, 'ocrRequired')
    assert.equal(rows[0].blocking, true)
    assert.equal(rows[0].ocr.skipped, '1–2')
    assert.deepEqual(rows[0].ocr.reasons, [key])
  }
})

test('partial OCR shows translated provenance and skipped pages in the actual preview setup', async () => {
  const { createI18n } = await import('vue-i18n')
  for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
    const document = (await load('src/locales/lang/' + locale + '/views/document.ts')).default
    const labels = document.upload
    const i18n = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: { views: { document } } },
    })
    const { state } = await mountSplit(
      {
        async postSplitDocument() {
          return {
            data: [
              scanned({
                ocr: { pages: [1, 2], skipped_pages: [4], language: 'eng+chi_sim' },
                warnings: ['ocr_applied', 'ocr_partial', 'ocr_limit', 'pdf_layout_review'],
              }),
            ],
          }
        },
      },
      i18n.global,
    )
    await state.splitDocument()
    const rows = state.notices.value
    assert.deepEqual(
      rows.map((n) => n.key),
      ['layoutReview', 'ocrPartial'],
    )
    assert.equal(state.canImport.value, true)
    const description = state.ocrSummary(rows[1])
    for (const word of ['1–2', '4', labels.ocrEnglish, labels.ocrSimplified, labels.ocrLimit])
      assert.ok(description.includes(word))
    assert.doesNotMatch(description, /views\.document\.upload\.|\{pages\}|\{language\}/)
    for (const key of [
      'ocrRequired',
      'ocrApplied',
      'ocrPartial',
      'ocrLimit',
      'ocrFailed',
      'ocrUnavailable',
      'ocrTraditional',
      'ocrMixedReview',
      'ocrReviewPages',
    ])
      assert.ok(labels[key])
    state.paragraphList.value[0].content = []
    assert.equal(state.canImport.value, false)
    i18n.dispose()
  }
})

test('OCR retry with a blank scan leaves no stale text or preview pair to discard', async () => {
  const calls = []
  let count = 0
  const { state, unmount } = await mountSplit({
    async postSplitDocument() {
      if (++count === 1) return { data: [scanned()] }
      return {
        data: [
          {
            name: 'blank.pdf',
            warnings: ['ocr_required', 'ocr_failed'],
            content: [],
            ocr: { pages: [], skipped_pages: [1], language: 'eng' },
          },
        ],
      }
    },
    async discardDocumentPreview(_, data) {
      calls.push(data)
    },
  })
  await state.splitDocument()
  assert.equal(state.canImport.value, true)
  await state.splitDocument()
  assert.deepEqual(state.paragraphList.value[0].content, [])
  assert.equal(state.canImport.value, false)
  assert.equal(state.notices.value[0].key, 'ocrRequired')
  unmount()
  assert.deepEqual(calls, [{ previews: [makePair(7)] }])
})

test('sparse native text over a large image is marked for manual review without claiming OCR', () => {
  const file = {
    name: 'hybrid.pdf',
    content: [{ content: 'Original footer' }],
    warnings: ['ocr_mixed_review'],
    ocr: { pages: [], skipped_pages: [], review_pages: [2, 3] },
  }
  const rows = preview.previewNotices([file])
  assert.equal(rows.length, 1)
  assert.equal(rows[0].key, 'ocrMixedReview')
  assert.equal(rows[0].ocr.review, '2–3')
  assert.equal(rows[0].blocking, false)
  const combined = preview.previewNotices([
    { ...file, warnings: ['ocr_applied', 'ocr_mixed_review'], ocr: { ...file.ocr, pages: [1] } },
  ])
  assert.deepEqual(
    combined.map((row) => row.key),
    ['ocrMixedReview', 'ocrApplied'],
  )
  assert.equal(combined[1].ocr.pages, '1')
})

test('same-page OCR identifies native plus scan text only for confirmed pages', () => {
  const file = scanned({
    warnings: ['ocr_applied', 'ocr_partial', 'ocr_mixed_review', 'pdf_numeric_review'],
    ocr: {
      pages: [1, 2, 4, 5],
      skipped_pages: [6],
      review_pages: [3],
      numeric_review_pages: [2, 5],
      hybrid_pages: [2, 4, 5, 5, 6, 3, 0, -1, '1'],
    },
  })
  const rows = preview.previewNotices([file])
  assert.equal(rows.find((r) => r.key === 'ocrPartial').ocr.hybrid, '2, 4–5')
  assert.equal(rows.find((r) => r.key === 'ocrMixedReview').ocr.review, '3')
  assert.equal(rows.find((r) => r.key === 'numericReview').ocr.review, '2, 5')
  assert.ok(rows.every((row) => !row.blocking))
  for (const change of [
    { warnings: ['ocr_mixed_review'], ocr: { review_pages: [1], hybrid_pages: [1] } },
    { warnings: ['ocr_failed'], ocr: { pages: [1], hybrid_pages: [1] } },
    { content: [], ocr: { pages: [1], hybrid_pages: [1] } },
    { ocr: { pages: [1], hybrid_pages: [2] } },
    { ocr: { pages: [1], skipped_pages: [1], hybrid_pages: [1] } },
    { ocr: { pages: [1], review_pages: [1], hybrid_pages: [1] } },
  ]) {
    const uncertain = preview.previewNotices([scanned(change)])
    assert.ok(uncertain.every((row) => !row.ocr?.hybrid))
  }
})

test('the translated preview preserves native and OCR titles and scopes numerical review by page', async () => {
  const { createI18n } = await import('vue-i18n')
  for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
    const document = (await load('src/locales/lang/' + locale + '/views/document.ts')).default
    const i18n = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: { views: { document } } },
    })
    const content = [
      { title: 'PDF p. 3 (native)', content: 'Heading' },
      { title: 'PDF p. 3 (OCR)', content: '7.73' },
    ]
    const { state } = await mountSplit(
      {
        async postSplitDocument() {
          return {
            data: [
              scanned({
                content,
                ocr: { pages: [1, 3], hybrid_pages: [3], numeric_review_pages: [1] },
                warnings: ['ocr_applied', 'pdf_numeric_review'],
              }),
            ],
          }
        },
      },
      i18n.global,
    )
    await state.splitDocument()
    assert.equal(state.canImport.value, true)
    assert.deepEqual(state.paragraphList.value[0].content, content)
    const rows = state.notices.value
    const label = document.upload.ocrHybridPages
    assert.ok(label && label.includes('{pages}'))
    const success = state.ocrSummary(rows.find((row) => row.key === 'ocrApplied'))
    assert.ok(success.includes(label.replace('{pages}', '3')))
    assert.doesNotMatch(success, /views\.document\.upload\.|\{pages\}/)
    const review = state.ocrSummary(rows.find((row) => row.key === 'numericReview'))
    assert.equal(review, document.upload.ocrReviewPages.replace('{pages}', '1'))
    i18n.dispose()
  }
})

test('PDF language controls are per upload, not inferred from display locale, and reset when PDFs leave', async () => {
  const knowledge = vue.reactive({ documentsFiles: [{ name: 'notes.txt' }], documentsType: 'txt' })
  const { default: component } = await load('src/views/document/UploadDocument.vue', {
    vue: { ...vue, onUnmounted() {} },
    'vue-router': {
      useRouter: () => ({}),
      useRoute: () => ({
        query: { id: 'qa' },
        params: { folderId: 'default', type: '0' },
        path: '/knowledge/document/upload/default/0',
      }),
    },
    '@/stores': () => ({ knowledge }),
    '@/locales': { t: (key) => key },
  })
  const state = component.setup({}, { expose() {} })
  assert.equal(state.hasPdf.value, false)
  knowledge.documentsFiles.push({ name: 'scan.PDF' })
  await vue.nextTick()
  assert.equal(state.hasPdf.value, true)
  assert.equal(state.ocrLanguage.value, 'auto')
  state.ocrLanguage.value = 'zh-Hant'
  knowledge.documentsFiles.splice(1, 1)
  await vue.nextTick()
  assert.equal(state.hasPdf.value, false)
  assert.equal(state.ocrLanguage.value, 'auto')
  knowledge.documentsType = 'QA'
  knowledge.documentsFiles.push({ name: 'scan.pdf' })
  assert.equal(state.hasPdf.value, false)
  for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
    const labels = (await load('src/locales/lang/' + locale + '/views/document.ts')).default.upload
    for (const key of ['ocrPicker', 'ocrAuto', 'ocrRepreview']) assert.ok(labels[key])
  }
})

test('OCR language changes invalidate the old preview; reversion is local and reparse releases only its pairs', async () => {
  const props = vue.reactive({ ocrLanguage: 'auto' })
  const events = []
  let n = 0
  const { state, unmount } = await mountSplit(
    {
      async postSplitDocument(_, form) {
        events.push(form.getAll('ocr_language'))
        return { data: [scanned(makePair(++n))] }
      },
      async discardDocumentPreview(_, data) {
        events.push(data.previews)
      },
    },
    {},
    props,
  )
  await state.splitDocument()
  assert.deepEqual(events, [[]])
  assert.equal(state.canImport.value, true)
  props.ocrLanguage = 'zh-Hant'
  assert.equal(state.canImport.value, false)
  assert.equal(state.needsPreview.value, true)
  props.ocrLanguage = 'auto'
  assert.equal(state.canImport.value, true)
  assert.deepEqual(events, [[]])
  for (const language of ['zh-Hant', 'zh-Hans', 'en', 'auto']) {
    props.ocrLanguage = language
    const previous = n
    assert.equal(state.canImport.value, false)
    await state.splitDocument()
    assert.equal(state.needsPreview.value, false)
    assert.equal(state.canImport.value, true)
    assert.deepEqual(events.slice(-2), [
      [makePair(previous)],
      language === 'auto' ? [] : [language],
    ])
  }
  const finish = state.beginCommit()
  finish(true)
  unmount()
  assert.equal(events.length, 9)
})

test('language change during parsing cannot commit a response for a different language', async () => {
  let resolve
  const pending = new Promise((ok) => {
    resolve = ok
  })
  const props = vue.reactive({ ocrLanguage: 'zh-Hans' })
  const { state } = await mountSplit({ postSplitDocument: () => pending }, {}, props)
  const split = state.splitDocument()
  await sleep(0)
  props.ocrLanguage = 'zh-Hant'
  resolve({ data: [scanned()] })
  await split
  assert.equal(state.needsPreview.value, true)
  assert.equal(state.canImport.value, false)
})

// Exercise actual editing setup and payloads with simulated input, Element validation and transport.

async function correctionSetup(transport) {
  const dependencies = {
    vue: { ...vue, onUnmounted() {} },
    lodash: (await import('lodash')).default,
    'vue-router': {
      useRouter: () => ({ push() {} }),
      useRoute: () => ({
        query: { id: 'qa' },
        params: { folderId: 'default', type: '0', id: 'qa', documentId: 'qa-pdf' },
        path: '/knowledge/document/upload/default/0',
      }),
    },
    '@/stores': () => ({
      knowledge: {
        documentsType: 'txt',
        documentsFiles: [],
        saveDocumentsFile() {},
        saveDocumentsType() {},
      },
    }),
    '@/utils/dynamics-api/shared-api': { loadSharedApi: () => transport },
    '@/utils/message': { MsgSuccess() {} },
    '@/locales': { t: (key) => key },
  }
  return async (file, props = {}, emit = () => {}) =>
    (await load('src/views/' + file + '.vue', dependencies)).default.setup(props, {
      emit,
      expose() {},
    })
}

test('manual scan correction before import changes one paragraph, not its source page or neighboring text', async () => {
  const doc = scanned({
    content: [
      { title: 'PDF p. 1 (native)', content: 'Synthetic header 724' },
      { title: 'PDF p. 1 (OCR)', content: 'Synthetic marker 7.74' },
      { title: 'PDF p. 2 (OCR)', content: 'Unchanged page 2' },
    ],
  })
  const sent = []
  const transport = {
    async postSplitDocument() {
      return { data: [doc] }
    },
    async putMulDocument(id, payload) {
      sent.push({ id, payload })
    },
  }
  const { state, unmount } = await mountSplit(transport)
  await state.splitDocument()
  const setup = await correctionSetup(transport)
  const previewDoc = state.paragraphList.value[0]
  const list = await setup(
    'knowledge/component/ParagraphList',
    { modelValue: previewDoc.content, isConnect: false },
    (event, value) => {
      assert.equal(event, 'update:modelValue')
      previewDoc.content = value
    },
  )
  const editor = await setup(
    'knowledge/component/EditParagraphDialog',
    { isConnect: false },
    (event, value) => {
      assert.equal(event, 'updateContent')
      list.updateContent(value)
    },
  )
  list.EditParagraphDialogRef.value = { open: editor.open }
  list.editHandle(previewDoc.content[1], 1)
  const form = await setup('paragraph/component/ParagraphForm', {
    data: editor.detail.value,
    isEdit: true,
  })
  form.paragraphFormRef.value = { validate: (validate) => validate(true) }
  editor.paragraphFormRef.value = { form: form.form, validate: form.validate }
  assert.equal(form.form.value.content, 'Synthetic marker 7.74')
  form.form.value.content = 'Synthetic marker 7.73'
  assert.equal(previewDoc.content[1].content, 'Synthetic marker 7.74')
  await editor.submitHandle()
  assert.equal(editor.dialogVisible.value, false)
  assert.equal(previewDoc.content[1].content, 'Synthetic marker 7.73')
  const uploader = await setup('document/UploadDocument')
  uploader.SetRulesRef.value = state
  await uploader.submit()
  unmount()
  assert.equal(uploader.submitFailed.value, false)
  assert.deepEqual(sent, [
    {
      id: 'qa',
      payload: [
        {
          name: doc.name,
          source_file_id: doc.source_file_id,
          paragraphs: [
            doc.content[0],
            { ...doc.content[1], content: 'Synthetic marker 7.73' },
            doc.content[2],
          ],
        },
      ],
    },
  ])
  assert.equal(doc.content[1].content, 'Synthetic marker 7.74')
})

test('after import a paragraph correction uses its own document and paragraph IDs and is reversible', async () => {
  let row = {
    title: 'PDF p. 1 (OCR)',
    content: 'Synthetic marker 7.74',
    id: 'qa-row',
    document_id: 'qa-pdf',
  }
  const puts = []
  const setup = await correctionSetup({
    async putParagraph(kb, doc, paragraph, form) {
      puts.push([kb, doc, paragraph, form.title, form.content])
      return { data: { ...row, ...form } }
    },
  })
  for (const target of ['Synthetic marker 7.73', 'Synthetic marker 7.74']) {
    const dialog = await setup(
      'paragraph/component/ParagraphDialog',
      { apiType: 'workspace' },
      (event, value) => {
        assert.equal(event, 'refresh')
        row = value
      },
    )
    dialog.open(row, 'edit')
    const form = await setup('paragraph/component/ParagraphForm', {
      data: dialog.detail.value,
      isEdit: true,
    })
    form.paragraphFormRef.value = { validate: (validate) => validate(true) }
    dialog.paragraphFormRef.value = { form: form.form, validate: form.validate }
    form.form.value.content = target
    await dialog.submitHandle()
    await vue.nextTick()
    assert.equal(dialog.isEdit.value, false)
    assert.equal(row.content, target)
  }
  assert.deepEqual(puts, [
    ['qa', 'qa-pdf', 'qa-row', 'PDF p. 1 (OCR)', 'Synthetic marker 7.73'],
    ['qa', 'qa-pdf', 'qa-row', 'PDF p. 1 (OCR)', 'Synthetic marker 7.74'],
  ])
})

const realNames = () => ({
  ...makePair(21),
  name: 'scan.pdf',
  warnings: ['ocr_applied'],
  ocr: {
    pages: [1, 2],
    name_checks: [
      { page: 1, source: '石狮祥艺', candidate: '石狮祥芝', offset: 0 },
      { page: 1, source: '石狮祥艺库西', candidate: '石狮祥芝库西', offset: 8 },
    ],
  },
  content: [
    { title: 'PDF p. 1 (native)', content: '石狮祥艺' },
    { title: 'PDF p. 1 (OCR)', content: '原题石狮祥芝库西。石狮祥艺库西；同意石狮祥艺“9.28”。' },
    { title: 'PDF p. 2 (OCR)', content: '石狮祥艺机构' },
  ],
})

test('name hints require confirmed OCR text, prefer longer matches and ignore stale offsets', () => {
  const file = realNames()
  const saved = structuredClone(file)
  const hits = preview.ocrNameHits(file, '')
  assert.deepEqual(hits.map((h) => [h.page, h.row, h.start, h.source, h.candidate]), [
    [1, 1, 9, '石狮祥艺库西', '石狮祥芝库西'],
    [1, 1, 18, '石狮祥艺', '石狮祥芝'],
  ])
  assert.deepEqual(file, saved)
  for (const change of [
    { skipped_pages: [1] }, { review_pages: [1] }, { pages: [2] },
    { name_checks: null }, { name_checks: [null, {}, { page: 1, source: '石狮祥艺', candidate: '石狮祥8' }] },
  ]) assert.deepEqual(preview.ocrNameHits({ ...file, ocr: { ...file.ocr, ...change } }, ''), [])
  assert.deepEqual(preview.ocrNameHits({ ...file, warnings: ['ocr_failed'] }, ''), [])
  assert.deepEqual(preview.ocrNameHits({ ...file, warnings: {} }, ''), [])
  const conflicting = structuredClone(file)
  conflicting.ocr.name_checks.push({ page: 1, source: '石狮祥艺', candidate: '石狮祥义' })
  assert.deepEqual(preview.ocrNameHits(conflicting, '').map((hit) => hit.source), ['石狮祥艺库西'])
  assert.deepEqual(preview.ocrNameHits(file, '9.29'), [])
  assert.deepEqual(preview.ocrNameHits(file, '石狮'), [])
  assert.deepEqual(preview.ocrNameHits(file, '石狮祥芝').map((h) => h.row), [1, 1, 2])
})

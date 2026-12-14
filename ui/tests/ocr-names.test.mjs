// Actual Vue templates and Element Plus controls. Only the parser and save endpoints are fixtures.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<div id="app"></div>', { pretendToBeVisual: true })
for (const key of [
  'window',
  'document',
  'SVGElement',
  'MouseEvent',
  'KeyboardEvent',
  'HTMLButtonElement',
  'HTMLInputElement',
  'HTMLFormElement',
  'Element',
  'HTMLElement',
  'Node',
  'MutationObserver',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
]) {
  globalThis[key] = dom.window[key]
}
globalThis.ResizeObserver = window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}
const vue = await import('vue')
const { createI18n } = await import('vue-i18n')
const { compileScript, parse } = await import('vue/compiler-sfc')
const { transformWithEsbuild } = await import('vite')
const { default: ElementPlus } = await import('element-plus')

async function load(file, imports = {}) {
  const filename = 'src/' + file
  let code = readFileSync(filename, 'utf8')
  if (file.endsWith('.vue')) {
    const { descriptor, errors } = parse(code, { filename })
    assert.deepEqual(errors, [])
    code = compileScript(descriptor, { id: 'ocr-review', inlineTemplate: true }).content
  }
  const compiled = await transformWithEsbuild(code, 'component.ts', {
    format: 'cjs',
    target: 'es2022',
  })
  const mod = { exports: {} }
  new Function('module', 'exports', 'require', compiled.code)(mod, mod.exports, (id) =>
    id === 'vue' ? vue : (imports[id] ?? {}),
  )
  return mod.exports
}

const preview = await load('views/document/upload/preview.ts')
const review = await load('views/document/upload/OcrNameReview.vue', { './preview': preview })
const fixture = {
  name: 'scan.pdf',
  warnings: ['ocr_applied'],
  source_file_id: 'new-copy',
  ocr: {
    pages: [1, 2],
    name_checks: [
      { page: 1, source: '石狮祥艺', candidate: '石狮祥芝', offset: 0 },
      { page: 1, source: '石狮祥艺库西', candidate: '石狮祥芝库西', offset: 10 },
    ],
  },
  content: [
    { title: 'PDF p. 1 (native)', content: '石狮祥艺' },
    { title: 'PDF p. 1 (OCR)', content: '石狮祥艺库西；同意石狮祥艺“9.28”。' },
    { title: 'PDF p. 2 (OCR)', content: '石狮祥艺机构' },
  ],
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 20))
const all = (selector) => [...document.querySelectorAll(selector)]
const click = async (node) => {
  assert.ok(node && !node.disabled)
  node.click()
  await flush()
}
const fill = async (value) => {
  const input = document.querySelector('.ocr-name-review input')
  input.value = value
  input.dispatchEvent(new window.Event('input', { bubbles: true }))
  await flush()
}

for (const locale of ['zh-CN', 'zh-Hant', 'en-US']) {
  test(locale + ': review, edit once, undo, and save only a disabled reparse copy', async (t) => {
    const doc = (await load('locales/lang/' + locale + '/views/document.ts')).default
    const i18n = createI18n({
      legacy: false,
      locale,
      missingWarn: false,
      fallbackWarn: false,
      messages: { [locale]: { views: { document: doc } } },
    })
    const source = new File(['%PDF-1.7'], fixture.name, { type: 'application/pdf' })
    const knowledge = {
      documentsType: 'pdf-reparse',
      documentsFiles: [{ name: source.name, raw: source }],
      saveDocumentsFile() {},
      saveDocumentsType() {},
    }
    const saves = []
    const imports = {
      './preview': preview,
      './OcrNameReview.vue': review,
      '@/views/knowledge/component/ParagraphPreview.vue': { render: () => null },
      '@/stores': () => ({ knowledge }),
      '@/locales': i18n.global,
      '@/utils/message': { MsgSuccess() {} },
      'vue-router': {
        useRoute: () => ({
          query: { id: 'qa' },
          params: { folderId: 'root', type: 0 },
          path: '/knowledge/document/upload/root/0',
        }),
        useRouter: () => ({ push() {} }),
      },
      '@/utils/dynamics-api/shared-api': {
        loadSharedApi: () => ({
          async postSplitDocument(id, form) {
            assert.equal(await form.get('file').text(), await source.text())
            return { data: [fixture] }
          },
          async putMulDocument(id, docs) {
            saves.push([id, docs])
          },
        }),
      },
    }
    imports['./upload/SetRules.vue'] = await load('views/document/upload/SetRules.vue', imports)
    const upload = await load('views/document/UploadDocument.vue', imports)
    const app = vue.createApp(upload.default).use(i18n).use(ElementPlus)
    for (const name of ['BackButton', 'AppIcon']) app.component(name, { render: () => null })
    app.mount('#app')
    t.after(() => app.unmount())
    await flush()
    assert.equal(all('.name-hit').length, 2)
    const href = all('.name-hit a')[0].href
    assert.match(href, /^blob:.*#page=1$/)
    assert.equal(saves.length, 0)
    await click(all('.name-hit button')[1])
    assert.deepEqual(
      all('.name-hit mark').map((m) => m.textContent),
      ['石狮祥艺库西'],
    )
    await click(all('.ocr-name-review > button')[0])
    assert.equal(all('.name-hit').length, 2)
    await fill('9.29')
    assert.equal(all('.name-hit').length, 0)
    await fill('石狮祥芝')
    assert.equal(all('.name-hit').length, 3)
    await click(all('.name-hit button')[1])
    assert.equal(all('.name-hit').length, 2)
    assert.equal(saves.length, 0)
    assert.ok(!document.querySelector('.ocr-name-review').textContent.includes('views.document'))
    await click(all('.upload-document__footer .el-button--primary')[0])
    assert.deepEqual(saves, [
      [
        'qa',
        [
          {
            name: doc.upload.reparsePrefix + 'scan.pdf',
            is_active: false,
            source_file_id: 'new-copy',
            paragraphs: [
              fixture.content[0],
              { title: 'PDF p. 1 (OCR)', content: '石狮祥艺库西；同意石狮祥芝“9.28”。' },
              fixture.content[2],
            ],
          },
        ],
      ],
    ])
    assert.equal(fixture.content[1].content, '石狮祥艺库西；同意石狮祥艺“9.28”。')
    assert.equal(await source.text(), '%PDF-1.7')
  })
}

test('same-name PDFs are not linked by guess; another edit invalidates undo and pending commits freeze controls', async (t) => {
  const file = vue.ref(structuredClone(fixture))
  const disabled = vue.ref(false)
  const source = {
    name: file.value.name,
    raw: new File(['abc'], file.value.name, { type: 'application/pdf' }),
  }
  const app = vue
    .createApp(() =>
      vue.h(review.default, {
        modelValue: file.value,
        'onUpdate:modelValue': (doc) => {
          file.value = doc
        },
        files: [source, source],
        disabled: disabled.value,
      }),
    )
    .use(ElementPlus)
  app.config.globalProperties.$t = (key) => key
  app.mount('#app')
  t.after(() => app.unmount())
  assert.equal(all('.name-hit a').length, 0)
  disabled.value = true
  await vue.nextTick()
  assert.ok(all('.name-hit button').every((button) => button.disabled))
  disabled.value = false
  await vue.nextTick()
  await click(all('.name-hit button')[0])
  assert.equal(all('.ocr-name-review > button').length, 1)
  file.value.content[1].content = '手工修订'
  await vue.nextTick()
  assert.equal(all('.ocr-name-review > button').length, 0)
})

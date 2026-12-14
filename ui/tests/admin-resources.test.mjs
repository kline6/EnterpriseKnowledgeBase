// Offline contract test: compile shipped Sass + real Vue templates, then check
// the emitted selectors against representative route/teleport DOM fragments.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { selectAll } from 'css-select'
import { parseDocument } from 'htmlparser2'
import postcss from 'postcss'
import * as sass from 'sass'
import { compileTemplate, parse } from 'vue/compiler-sfc'

const style = postcss.parse(sass.compile('src/styles/admin-resources.scss').css)
const dialogs = [
  'application/component/CreateApplicationDialog',
  ...['', 'Lark', 'Web', 'Workflow'].map(
    (kind) => 'knowledge/create-component/Create' + kind + 'KnowledgeDialog',
  ),
  'tool/WorkflowFormDialog',
  'model/component/CreateModelDialog',
  'model/component/SelectProviderDialog',
]

function template(file) {
  const filename = 'src/' + file + '.vue'
  const { errors, descriptor } = parse(readFileSync(filename, 'utf8'), { filename })
  assert.deepEqual(errors, [], filename)
  const source = descriptor.template.content
  assert.deepEqual(compileTemplate({ source, filename, id: 'resources' }).errors, [], filename)
  return source
}

function rule(prop, value) {
  const hits = []
  style.walkDecls(prop, (d) => {
    if (d.value === value) hits.push(d.parent.selector)
  })
  assert.ok(hits.length, prop + ': ' + value)
  return hits.join(', ')
}

const primary = rule('background', 'var(--kline-admin-accent)')
const cards = rule('--el-card-border-radius', 'var(--kline-radius-lg)')

function fixture(page, shell = 'kline-admin') {
  return parseDocument(`<body>
    <div id="app"><section class="${shell}"><div class="${page}">
      <button class="el-button el-button--primary" id="create"></button>
      <button class="el-button el-button--primary is-disabled" id="disabled"></button>
      <button class="el-button el-button--primary is-link" id="link"></button>
      <button class="el-button el-button--danger" id="danger"></button>
      <div class="el-card card-box" id="resource-card"></div>
    </div></section></div>
    <div class="el-dialog kline-resource-dialog"><button id="portal" class="el-button--primary"></button></div>
    <div class="el-dialog"><button id="other" class="el-button--primary"></button></div>
    <div class="chat-embed"><div class="el-card"></div><button class="el-button--primary"></button></div>
  </body>`)
}

test('the production entry imports the scoped theme after the legacy skin', () => {
  const css = readFileSync('src/styles/index.scss', 'utf8')
  assert.match(css, /@use '\.\/kline-design\.scss';\s*@use '\.\/admin-resources\.scss';/)
  assert.match(template('layout/layout-template/AdminShell'), /class="[^"]*\bkline-admin\b/)
  assert.doesNotMatch(style.toString(), /url\(|@font-face|(?:linear|radial)-gradient\(/)
  style.walkDecls((d) => {
    assert.doesNotMatch(d.prop, /^--(?:el-color|tag)-(?:success|warning|danger)/)
    assert.match(d.parent.selector, /\.kline-admin/)
  })
  assert.match(rule('outline', '2px solid var(--kline-admin-primary)'), /:focus-visible/)
})

for (const name of ['application', 'knowledge', 'tool', 'model']) {
  test(
    name + ': route and opted-in dialog get the action surface, not neighboring controls',
    () => {
      const page = name + '-manage'
      assert.ok(template('views/' + name + '/index').includes('class="' + page + '"'))
      const doc = fixture(page)
      assert.deepEqual(
        selectAll(primary, doc).map((node) => node.attribs.id),
        ['create', 'portal'],
      )
      assert.deepEqual(
        selectAll(cards, doc).map((node) => node.attribs.id),
        ['resource-card'],
      )
      assert.equal(selectAll(primary, fixture(page, 'kline-admin custom-theme')).length, 0)
    },
  )
}

test('Home quick-create themes only the marked body dialog, never Home controls or menus', () => {
  const home = template('views/home/index')
  assert.match(home, /class="home-scroll"[\s\S]+class="home"/)
  const dom = (theme = '') =>
    parseDocument(`<body>
      <section class="kline-admin ${theme}"><div class="home-scroll"><div class="home">
        <button class="el-button--primary"></button>
      </div></div></section>
      <div class="el-dialog kline-resource-dialog"><button class="el-button--primary" id="save"></button></div>
      <div class="el-dialog"><button class="el-button--primary"></button></div>
      <ul class="el-dropdown-menu create-dropdown"><li class="el-button--primary"></li></ul>
    </body>`)
  assert.deepEqual(
    selectAll(primary, dom()).map((node) => node.attribs.id),
    ['save'],
  )
  assert.equal(selectAll(primary, dom('custom-theme')).length, 0)
})

test('unrelated pages, chat, and unmarked dialogs keep their own skin', () => {
  for (const doc of [
    fixture('home'),
    fixture('chat-pc', ''),
    fixture('model-manage', ''),
    fixture('workflow'),
  ]) {
    assert.equal(selectAll(primary, doc).length, 0)
    assert.equal(selectAll(cards, doc).length, 0)
  }
  for (const name of dialogs) {
    const source = template('views/' + name)
    assert.match(source, /<el-dialog\s+class="kline-resource-dialog"[^>]*\bappend-to-body\b/)
  }
})

test('text, solid CTA and white surface retain at least 4.5:1 contrast', () => {
  for (const key of ['accent', 'primary', 'muted', 'ink']) {
    let count = 0
    style.walkDecls('--kline-admin-' + key, ({ value }) => {
      if (!value.startsWith('#')) return
      count += 1
      const [r, g, b] = value
        .slice(1)
        .match(/../g)
        .map((s) => parseInt(s, 16) / 255)
        .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      const luminance = r * 0.2126 + g * 0.7152 + b * 0.0722
      assert.ok(1.05 / (luminance + 0.05) >= 4.5, key)
    })
    assert.ok(count > 0, key)
  }
})

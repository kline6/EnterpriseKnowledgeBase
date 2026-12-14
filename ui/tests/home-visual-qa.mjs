/**
 * Run against a newly issued, disposable loopback build only (no mock responses).
 * node ui/tests/home-visual-qa.mjs CONTAINER EXACT_ID PORT [read|create|preview]
 * read (default) never submits forms. create / preview require explicit approval:
 * create one labeled empty knowledge base, optionally preview a local synthetic
 * file and discard its preview, then delete only this exact empty test library.
 * Requires local Chrome and playwright-core. No browser, packages or fixtures
 * are downloaded. Only the explicitly selected fixture mode submits one synthetic test library.
 */
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash, randomBytes } from 'node:crypto'
import assert from 'node:assert/strict'

const [name, id, rawPort, mode = 'read'] = process.argv.slice(2)
const port = Number(rawPort)
assert(/^kline-ragqa-[a-z0-9]{12}$/.test(name) && /^[a-f0-9]{64}$/.test(id), 'Dedicated QA only')
assert(
  Number.isInteger(port) && port > 1023 && port < 65536 && ![8080, 10902, 14495].includes(port),
)
assert(['read', 'create', 'preview'].includes(mode))
const title = 'Kline QA 临时验收 ' + randomBytes(4).toString('hex')
const localModel = '42f63a3d-427e-11ef-b3ec-a8a1595801ab'
let created = '',
  submitted = false,
  cleaned = false,
  deletionApproved = false
const origin = 'http://127.0.0.1:' + port
function docker(...args) {
  return execFileSync('docker', ['--context', 'desktop-linux', ...args], {
    encoding: 'utf8',
    timeout: 10000,
    windowsHide: true,
  }).trim()
}
assert.equal(docker('inspect', '--format', '{{.Id}} {{.State.Running}}', name), id + ' true')
assert(
  docker('port', id)
    .split(/\r?\n/)
    .some((s) => s.endsWith(' -> 127.0.0.1:' + port)),
)

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const require = createRequire(import.meta.url)
const local = join(root, 'tmp', 'kline-ac-a11y', 'node_modules', 'playwright-core')
const { chromium } = require(existsSync(local) ? local : 'playwright-core')
const executablePath = join(
  process.env.ProgramFiles,
  'Google',
  'Chrome',
  'Application',
  'chrome.exe',
)
assert(existsSync(executablePath), 'Local Chrome not available')
const output = join(
  root,
  'tmp',
  'kline-ac-a11y',
  'output',
  'playwright',
  'home-' + randomBytes(5).toString('hex'),
)
mkdirSync(output, { recursive: true })
const report = {
  cases: [],
  network: [],
  blocked: [],
  errors: [],
  files: [],
  counts: {},
  geometry: {},
}
console.log('OUTPUT', output)
const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: [
    '--disable-background-networking',
    '--disable-default-apps',
    '--disable-component-update',
    '--no-first-run',
    '--disable-sync',
    '--disable-extensions',
    '--disable-gpu',
    '--renderer-process-limit=2',
  ],
})
const context = await browser.newContext({
  viewport: { width: 1513, height: 1040 },
  deviceScaleFactor: 1,
  locale: 'zh-CN',
  acceptDownloads: false,
  serviceWorkers: 'block',
})
let authOK = false
const aggregate = new Map()
const names = ['application', 'knowledge', 'tool', 'model']
const cn = ['智能体', '知识库', '工具', '模型']
const pathOnly = (s) => new URL(s).pathname.replace(/[0-9a-f-]{32,}/gi, ':id')
await context.route('**/*', async (route) => {
  const u = new URL(route.request().url())
  if (u.origin !== origin && !['data:', 'blob:'].includes(u.protocol)) {
    report.blocked.push(u.protocol)
    return route.abort()
  }
  if (!report.loading && u.pathname.endsWith('/homepage/knowledge/aggregation')) {
    // Hold the real request briefly, never fulfill or alter it. Observe the UI before counts arrive.
    report.loading = { observed: false }
    try {
      const skeleton = page.locator('.home-resources .el-skeleton:visible').first()
      await skeleton.waitFor({ state: 'visible', timeout: 750 })
      report.loading.observed = true
      report.loading.values = await page.locator('.home-resources .large-number:visible').count()
    } catch {
      /* record a separate failed loading assertion */
    }
  }
  if (
    route.request().method() === 'DELETE' &&
    (!deletionApproved || !created || !u.pathname.endsWith('/knowledge/' + created))
  ) {
    report.blocked.push('unexpected delete')
    return route.abort()
  }
  if (route.request().method() === 'POST' && u.pathname.endsWith('/knowledge/base')) {
    const body = route.request().postDataJSON()
    if (
      mode === 'read' ||
      submitted ||
      body.name !== title ||
      body.embedding_model_id !== localModel
    ) {
      report.blocked.push('unverified create')
      return route.abort()
    }
    submitted = true
  }
  return route.continue()
})
const page = await context.newPage()
page.setDefaultTimeout(3000)
const diagnose = (s) =>
  [
    'Failed to fetch dynamically imported module',
    'does not provide an export',
    'Cannot access',
    'before initialization',
    'Failed to resolve module',
    'Loading chunk',
  ].find((k) => s.includes(k))
page.on('pageerror', (e) => report.errors.push(diagnose(e.message) || String(e.name).slice(0, 30)))
page.on('console', (m) => {
  const k = diagnose(m.text())
  if (k) report.errors.push(k)
})
page.on('response', async (response) => {
  const endpoint = pathOnly(response.url())
  if (response.status() >= 400) report.network.push([response.status(), endpoint])
  const m = endpoint.match(/\/homepage\/(\w+)\/aggregation$/)
  if (m && response.ok()) {
    const count = (report.counts[m[1]] ?? 0) + 1
    report.counts[m[1]] = count
    try {
      const body = await response.json()
      if (body.code === 200 && names.includes(m[1]) && count === 1) aggregate.set(m[1], body.data)
    } catch {
      /* navigation may cancel nonessential responses */
    }
  }
})
const loc = (s) => page.locator(s)
const wait = (ms) => page.waitForTimeout(ms)
const visible = async (s) => loc(s).first().waitFor({ state: 'visible' })
const routeIs = (path) =>
  page.waitForURL((u) => u.origin === origin && u.pathname === '/admin/' + path)
const sleepUntil = async (predicate, attempts = 30) => {
  for (let i = 0; i < attempts; i++) {
    if (await predicate()) return
    await wait(100)
  }
  throw new Error('Unmet condition')
}
const home = async () => {
  if (new URL(page.url()).pathname !== '/admin/home')
    await page.goto(origin + '/admin/home', { waitUntil: 'domcontentloaded', timeout: 10000 })
  await visible('.home-hero__title')
  await visible('.resource-card')
  await page.evaluate(() => document.fonts.ready)
  await wait(280)
}
async function step(title, fn, critical = false) {
  try {
    const detail = await fn()
    report.cases.push({ title, ok: true, detail })
    console.log('PASS', title, JSON.stringify(detail ?? true))
  } catch (e) {
    // Do not echo raw browser calls, values from the login form or storage.
    const hint = e.name === 'AssertionError' ? e.message.split('\n')[0].slice(0, 120) : e.name
    const location = e.stack?.match(/home-visual-qa\.mjs:(\d+):/)?.[1]
    report.cases.push({ title, ok: false, hint, line: location })
    console.log('FAIL', title, hint, location || '')
    if (critical) throw new Error('Cannot continue: ' + title)
  }
}
async function snap(label) {
  assert(authOK && new URL(page.url()).pathname === '/admin/home', 'No private login screenshots')
  assert.equal(await loc('input[type=password]:visible, vite-error-overlay').count(), 0)
  await page.screenshot({
    path: join(output, label + '.png'),
    animations: 'disabled',
    timeout: 6000,
  })
  report.files.push(label)
}
async function layout(size) {
  const d = await page.evaluate(() => {
    const rect = (e) => {
      const r = e.getBoundingClientRect()
      return [r.x, r.y, r.width, r.height].map(Math.round)
    }
    const sel = [
      '.app-header',
      '.top-menu-container .active',
      '.home-hero__title',
      '.home-hero__art',
      '.home-section-title',
      '.quick-create-card',
      '.resource-card',
      '.large-number',
      '.home-monitor .el-select',
      '.monitor-item',
      '.monitor-value',
    ]
    const data = Object.fromEntries(
      sel.map((s) => [s, [...document.querySelectorAll(s)].filter((e) => e.offsetWidth).map(rect)]),
    )
    const over = [
      'html',
      '.app-main',
      '.home',
      '.home-hero',
      '.home-monitor',
      '.quick-create-card',
      '.resource-card',
      '.monitor-item',
    ].filter((s) =>
      [...document.querySelectorAll(s)].some(
        (e) => e.clientWidth && e.scrollWidth > e.clientWidth + 2,
      ),
    )
    const active = document.querySelector('.menu-item-container.active')
    const focus = active ? getComputedStyle(active).color : null
    // Decorative art may cross the hero's content edge into the page's own padding.
    // Keep the raw overflow observation; only exempt a bounded art overhang when
    // the title, art and all actionable areas remain inside the actual viewport.
    const hero = document.querySelector('.home-hero')
    const art = document.querySelector('.home-hero__art')
    const artInset = art ? window.innerWidth - art.getBoundingClientRect().right : -1
    const decoration = Boolean(
      hero &&
        art &&
        artInset >= 0 &&
        hero.scrollWidth - hero.clientWidth <= 8 &&
        art.getBoundingClientRect().left >= 0 &&
        data['.home-hero__title'].length === 1 &&
        data['.home-hero__title'].every(([x, , w]) => x >= 0 && x + w <= window.innerWidth),
    )
    return { data, over, focus, decoration }
  })
  report.geometry[size] = d
  const actionableOverflow = d.over.filter((s) => s !== '.home-hero' || !d.decoration)
  assert(!actionableOverflow.length, 'Horizontal overflow ' + actionableOverflow.join(','))
  const groups = ['.quick-create-card', '.resource-card', '.monitor-item']
  for (const selector of groups) {
    const rr = d.data[selector]
    assert.equal(rr.length, 4, 'Expected 4 ' + selector)
    for (const [x, , w] of rr) assert(x >= -1 && x + w <= size + 1, selector + ' outside width')
    if (size === 1513)
      assert(new Set(rr.map((r) => r[1])).size === 1, 'Not a single row: ' + selector)
    if (size < 480)
      assert(new Set(rr.map((r) => r[1])).size > 1, 'Missing mobile wrap: ' + selector)
  }
  return {
    ink: d.focus,
    hero: d.data['.home-hero__title'],
    sections: d.data['.home-section-title'],
  }
}

const modal = () => loc('.el-dialog:visible,.el-drawer:visible').last()
const nav = (label) => loc('.top-menu-container .menu-item-container').filter({ hasText: label })
const dismiss = async () => {
  await page.mouse.move(1, 1)
  if (await modal().count()) {
    const close = modal()
      .locator('.el-dialog__headerbtn:visible,.el-drawer__close-btn:visible')
      .first()
    if (await close.count()) await close.click()
    else await page.keyboard.press('Escape')
    await wait(380)
  }
  await page.keyboard.press('Escape')
}
async function openQuick(index) {
  await dismiss()
  const btn = loc('.quick-create-card').nth(index)
  await btn.scrollIntoViewIfNeeded()
  if (index === 3) await btn.click()
  else {
    await btn.hover()
    await wait(380)
    const item = loc('.create-dropdown:visible .el-dropdown-menu__item:visible').first()
    if (!(await item.isVisible())) await btn.click()
    await item.click()
  }
  await modal().waitFor({ state: 'visible' })
  await wait(420)
  const box = await modal().boundingBox()
  const vp = page.viewportSize()
  assert(box && box.x >= -1 && box.x + box.width <= vp.width + 1, 'Dialog exceeds viewport width')
  return [box.x, box.y, box.width, box.height].map(Math.round)
}
async function drive() {
  await step(
    'gate + real login',
    async () => {
      await page.goto(origin + '/admin/home', { waitUntil: 'domcontentloaded', timeout: 15000 })
      await page.waitForURL((u) => u.pathname === '/admin/login' && u.origin === origin, {
        timeout: 12000,
      })
      const form = loc('.login-form')
      await form.waitFor({ state: 'visible', timeout: 10000 })
      const identity = JSON.parse(docker('exec', id, 'cat', '/run/qa-only/parser.json'))
      assert(identity.username && identity.password)
      await form.locator('input').first().fill(identity.username)
      await form.locator('input[type=password]').fill(identity.password)
      await wait(550)
      assert.equal(
        await form.locator('input:visible').count(),
        2,
        'Additional manual login required',
      )
      await form.locator('input[type=password]').press('Enter')
      await page.waitForURL((u) => u.origin === origin && u.pathname === '/admin/home', {
        timeout: 14500,
      })
      await loc('.home-hero__title').waitFor({ state: 'visible', timeout: 15000 })
      authOK = true
      await home()
    },
    true,
  )
  await step('desktop capture + visual grid', async () => {
    await wait(550)
    await snap('desktop')
    return layout(1513)
  })
  await step('loading is not zero', () => {
    assert(report.loading?.observed && report.loading.values === 0, 'Missing loading-only state')
  })
  await step('real dashboard totals', async () => {
    await sleepUntil(() => aggregate.size === 4)
    const values = await loc('.resource-card .large-number').allTextContents()
    const expected = names.map((key) => Number(aggregate.get(key).total))
    assert.deepEqual(
      values.map((s) => Number(s.replace(/,/g, '').trim())),
      expected,
      'Dashboard and API totals diverge',
    )
    assert.equal(
      await loc('.top-menu-container .menu-item-container[aria-current=page]').count(),
      1,
    )
    return expected
  })
  await step('menu focus: Home End left right', async () => {
    const tabs = loc('.top-menu-container .menu-item-container:visible')
    const n = await tabs.count()
    assert(n >= 5, 'Incomplete menu')
    await tabs.first().focus()
    for (const [key, index] of [
      ['End', n - 1],
      ['Home', 0],
      ['ArrowRight', 1],
      ['ArrowLeft', 0],
    ]) {
      await page.keyboard.press(key)
      assert(
        await tabs.nth(index).evaluate((el) => el === document.activeElement),
        'Focus did not follow ' + key,
      )
    }
    return n
  })
  await step('agent remote filter has visible arrow', async () => {
    await visible('.home-monitor .home-agent-filter .el-select__caret')
  })
  await step('monitor: range query + agent selector', async () => {
    const cells = loc('.home-monitor .el-select')
    const previous = report.counts.monitoring || 0
    await cells.first().click()
    await loc('.el-select-dropdown__item:visible').filter({ hasText: '过去30天' }).click()
    await sleepUntil(() => report.counts.monitoring > previous)
    await cells.nth(1).click()
    await visible('.el-select-dropdown__item:visible')
    await page.keyboard.press('Escape')
    return report.counts.monitoring
  })
  for (const i of [0, 2, 3]) {
    await step('quick ' + names[i], async () => {
      const box = await openQuick(i)
      await dismiss()
      return box
    })
  }
  await step('quick knowledge + modal', async () => {
    const box = await openQuick(1)
    await snap('modal')
    await step('knowledge portal CTA, default theme', async () => {
      const primary = await modal()
        .locator('.el-dialog__footer .el-button--primary')
        .evaluate((el) => {
          const style = getComputedStyle(el)
          return [style.backgroundColor, style.backgroundImage]
        })
      assert.deepEqual(primary, ['rgb(229, 27, 19)', 'none'], 'Expected flat red action in portal')
      return primary
    })
    if (mode === 'read') {
      await dismiss()
      return box
    }
    const d = modal()
    await d.locator('input[maxlength="64"]').first().fill(title)
    await d
      .locator('textarea')
      .first()
      .fill('One isolated synthetic acceptance fixture. No user data.')
    await d.locator('.el-select').first().click()
    const options = loc('.select-model:visible .el-select-dropdown__item:visible:not(.is-disabled)')
    await options.first().waitFor({ state: 'visible' })
    assert.equal(await options.count(), 1, 'Require unique model in clean QA')
    await options.first().click()
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => pathOnly(r.url()).endsWith('/knowledge/base') && r.request().method() === 'POST',
        { timeout: 6000 },
      ),
      d.locator('.el-dialog__footer .el-button--primary').click(),
    ])
    const body = await response.json()
    assert(body.code === 200 && body.data.name === title, 'Wrong new library')
    created = body.data.id
    assert(body.data.embedding_model_id === localModel, 'Wrong provider')
    assert(/^[0-9a-f-]{36}$/.test(created), 'Missing new KB id')
    await page.waitForURL(
      (u) => u.pathname.includes('/knowledge/' + created + '/') && u.pathname.endsWith('/document'),
    )
    return { box, local: true, created: true }
  })
  if (created && mode === 'preview') {
    await step('one synthetic OCR split and discard', async () => {
      const file = join(root, 'tmp/kline-rag-ocr-dev/bilingual-dev.pdf')
      assert.equal(
        createHash('sha256').update(readFileSync(file)).digest('hex'),
        'dd23cae7e6e99187b2c6ccb13da4c2094436dcfb71e70a435bb7486a2006cc8e',
      )
      await page.getByRole('button', { name: '上传文档' }).first().click()
      await visible('.upload-component')
      assert.equal(new URL(page.url()).searchParams.get('id'), created)
      await loc('.upload-component input[type=file]').first().setInputFiles(file)
      await visible('.ocr-language')
      const next = loc('.upload-document__footer .el-button--primary').first()
      const [res] = await Promise.all([
        page.waitForResponse((r) => pathOnly(r.url()).endsWith('/document/split'), {
          timeout: 15500,
        }),
        next.click(),
      ])
      const data = (await res.json()).data[0]
      assert(
        data.ocr?.pages?.length && data.content?.length && data.warnings.includes('ocr_applied'),
        'No OCR text read back',
      )
      const words = data.content
        .map((x) => x.content)
        .join('')
        .replace(/\s+/g, '')
      assert(words.length > 40, 'No substantive OCR text')
      await loc('.upload-document').getByText(/OCR/).first().waitFor({ state: 'visible' })
      const [discard] = await Promise.all([
        page.waitForResponse((r) => pathOnly(r.url()).endsWith('/discard_preview'), {
          timeout: 5000,
        }),
        page.goBack({ waitUntil: 'domcontentloaded' }),
      ])
      assert.equal((await discard.json()).data.discarded, 1)
      return {
        pages: data.ocr.pages,
        chunks: data.content.length,
        chars: words.length,
        discarded: 1,
      }
    })
  }

  const overview = async () => {
    const [res] = await Promise.all([
      page.waitForResponse((r) => pathOnly(r.url()).endsWith('/homepage/knowledge/aggregation'), {
        timeout: 7000,
      }),
      page.goto(origin + '/admin/home', { waitUntil: 'domcontentloaded' }),
    ])
    await home()
    const count = (await res.json()).data.total
    assert.equal(
      String(count),
      (await loc('.resource-card .large-number').nth(1).innerText()).replace(/,/g, '').trim(),
    )
    return count
  }
  if (created) {
    await step('created: listing and dashboard +1', async () => {
      await page.goto(origin + '/admin/knowledge', { waitUntil: 'domcontentloaded' })
      await page.getByText(title, { exact: true }).first().waitFor({ state: 'visible' })
      const before = aggregate.get('knowledge').total
      const after = await overview()
      assert.equal(after, before + 1, 'Knowledge total did not increase')
      return { before, after }
    })
    await step('return only own empty QA fixture; count restored', async () => {
      await page.goto(origin + '/admin/knowledge', { waitUntil: 'domcontentloaded' })
      const card = loc('.card-box').filter({ has: page.getByText(title, { exact: true }) })
      await card.waitFor({ state: 'visible' })
      assert.equal(await card.count(), 1, 'Ambiguous QA card')
      assert.equal((await card.locator('.footer-content .bold').first().innerText()).trim(), '0')
      await card.hover()
      await card.locator('.card-footer .el-dropdown button').first().click()
      await loc('.el-dropdown-menu__item:visible')
        .filter({ hasText: /^\s*删除\s*$/ })
        .click()
      const box = loc('.el-message-box:visible')
      assert((await box.innerText()).includes(title), 'Wrong target confirmation')
      deletionApproved = true
      const [response] = await Promise.all([
        page.waitForResponse(
          (r) =>
            r.request().method() === 'DELETE' &&
            new URL(r.url()).pathname.endsWith('/knowledge/' + created),
          { timeout: 6000 },
        ),
        box.locator('button.danger,button.el-button--primary').last().click(),
      ])
      deletionApproved = false
      assert.equal((await response.json()).code, 200)
      cleaned = true
      await card.waitFor({ state: 'hidden' })
      const count = await overview()
      assert.equal(count, aggregate.get('knowledge').total, 'Baseline count did not settle')
      return count
    })
  }
  await step('mobile capture and wrap', async () => {
    await dismiss()
    await page.setViewportSize({ width: 390, height: 844 })
    await home()
    await snap('mobile')
    return layout(390)
  })
  await step('narrow nav scroll', async () => {
    const navBar = loc('.top-menu-container')
    const tabs = navBar.locator('button:visible')
    await tabs.first().focus()
    await page.keyboard.press('End')
    await wait(350)
    assert(
      await tabs.last().evaluate((el) => {
        const r = el.getBoundingClientRect(),
          p = el.parentElement.getBoundingClientRect()
        return el === document.activeElement && r.left >= p.left - 1 && r.right <= p.right + 1
      }),
      'End item clipped',
    )
    await page.keyboard.press('Home')
  })
  await step('mobile quick form fits', async () => {
    const rect = await openQuick(1)
    await snap('mobile-modal')
    await dismiss()
    return rect
  })
  await dismiss()
  await page.setViewportSize({ width: 1513, height: 1040 })
  await home()
  for (const [i, key] of names.entries()) {
    await step('resource route ' + key, async () => {
      await home()
      const target = loc('.resource-card').nth(i)
      await target.focus()
      await page.keyboard.press('Enter')
      await routeIs(key)
      await visible('.app-main')
      await wait(350)
      assert(
        !(await loc('.app-main')
          .getByText(/404|没有权限访问|暂无权限/)
          .count()),
        'Unavailable resource',
      )
      assert((await loc('.app-main').innerText()).trim().length > 0, 'Empty resource page')
      const btn = loc('.app-main .el-button--primary:visible').first()
      const color = (await btn.count())
        ? await btn.evaluate((el) => getComputedStyle(el).backgroundColor)
        : null
      return { cta: color }
    })
    await step('menu route ' + key, async () => {
      await home()
      await nav(cn[i]).first().click()
      await routeIs(key)
      await nav(cn[i]).first().waitFor({ state: 'visible' })
      await sleepUntil(
        async () => (await nav(cn[i]).first().getAttribute('aria-current')) === 'page',
      )
    })
  }
  await step('account menu, admin list, role, workspace', async () => {
    await home()
    await loc('.account-trigger').first().click()
    await loc('.avatar-dropdown:visible .el-dropdown-menu__item')
      .filter({ hasText: '系统管理' })
      .click()
    await routeIs('system/user')
    await visible('.el-table')
    for (const [label, path] of [
      ['角色管理', 'role'],
      ['工作空间', 'workspace'],
    ]) {
      await loc('#admin-sidebar .el-menu-item').filter({ hasText: label }).first().click()
      await routeIs('system/' + path)
      await visible('.el-table')
    }
  })
  await step('mobile sidebar + escape', async () => {
    await page.setViewportSize({ width: 390, height: 844 })
    await wait(400)
    const toggle = loc('button.sidebar-toggle')
    await toggle.click()
    await visible('.admin-navigation-drawer')
    await page.keyboard.press('Escape')
    await loc('.admin-navigation-drawer').waitFor({ state: 'hidden' })
    await wait(300)
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  })
}
try {
  await drive()
} catch (e) {
  report.errors.push('Interrupted: ' + e.name)
} finally {
  report.cleaned = !submitted || cleaned
  report.created = Boolean(created)
  if (submitted && !cleaned) {
    // The non-secret synthetic label and id allow tightly scoped cleanup after an interrupted check.
    writeFileSync(join(output, 'pending-fixture.json'), JSON.stringify({ title, created }))
  }
  report.ok =
    report.cleaned &&
    !report.errors.length &&
    !report.network.length &&
    !report.blocked.length &&
    report.cases.every((r) => r.ok)
  console.log(
    'END',
    JSON.stringify({
      ok: report.ok,
      cleaned: report.cleaned,
      created: report.created,
      files: report.files,
      errors: report.errors,
      network: report.network,
      blocked: report.blocked,
      count: report.cases.length,
    }),
  )
  writeFileSync(join(output, 'report.json'), JSON.stringify(report, null, 2))
  await browser.close()
  if (!report.ok) process.exitCode = 1
}

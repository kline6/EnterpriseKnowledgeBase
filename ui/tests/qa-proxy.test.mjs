// Real Vite proxy, synthetic loopback server. No application, login, or provider traffic.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { test } from 'node:test'
import { createServer as createVite, loadConfigFromFile } from 'vite'

async function loopback(t, handler) {
  const server = createServer(handler)
  await new Promise((resolve, reject) => {
    server.once('error', reject).listen(0, '127.0.0.1', resolve)
  })
  t.after(async () => {
    server.closeAllConnections()
    await new Promise((resolve) => server.close(resolve))
  })
  return 'http://127.0.0.1:' + server.address().port
}

const frame = (payload) => 'data: ' + JSON.stringify(payload) + '\n\n'

for (const mode of ['development', 'chat']) {
  test(mode + ': SSE flush, empty-answer terminal and status through proxy', async (t) => {
    const path = '/chat/api/chat_message/fixture'
    const requests = []
    let release
    const ready = new Promise((resolve) => (release = resolve))
    t.after(release)
    const first = frame({ is_end: false, content: '' })
    const last = frame({
      error: true,
      code: 500,
      content: '未收到回答',
      is_end: true,
      node_is_end: true,
    })
    const target = await loopback(t, async (req, res) => {
      requests.push([req.method, req.url, req.headers.host])
      req.resume()
      if (requests.length === 2) {
        res.writeHead(503).end()
        return
      }
      res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' })
      res.write(first)
      // A buffering proxy will time out: the terminal is gated by receipt of the first event.
      await ready
      const bytes = Buffer.from(last)
      const split = bytes.indexOf('未') + 1
      res.write(bytes.subarray(0, split))
      res.end(bytes.subarray(split))
    })

    const { config } = await loadConfigFromFile(
      { command: 'serve', mode },
      './vite.config.ts',
      undefined,
      'error',
      undefined,
      'runner',
    )
    const rule = config.server.proxy['/chat/api']
    assert.equal(rule.changeOrigin, true)
    const vite = await createVite({
      configFile: false,
      logLevel: 'error',
      mode,
      base: config.base,
      server: {
        middlewareMode: true,
        ws: false,
        hmr: false,
        watch: null,
        preTransformRequests: false,
        proxy: { '/chat/api': { ...rule, target } },
      },
      optimizeDeps: { noDiscovery: true, include: [] },
    })
    t.after(() => vite.close())
    const origin = await loopback(t, vite.middlewares)
    const post = () =>
      fetch(origin + path, {
        method: 'POST',
        headers: { Accept: 'text/event-stream', Connection: 'close' },
        body: '{}',
        redirect: 'error',
        signal: AbortSignal.timeout(5000),
      })
    const response = await post()
    assert.equal(response.status, 200)
    assert.match(response.headers.get('content-type'), /^text\/event-stream/)
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let streamed = ''
    while (!streamed.includes('\n\n')) {
      const { value, done } = await reader.read()
      assert.equal(done, false)
      streamed += value
    }
    assert.equal(streamed, first)
    release()
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      streamed += value
    }
    assert.equal(streamed, first + last)
    const unavailable = await post()
    assert.equal(unavailable.status, 503)
    assert.equal(await unavailable.text(), '')
    const expected = ['POST', path, new URL(target).host]
    assert.deepEqual(requests, [expected, expected])
  })
}

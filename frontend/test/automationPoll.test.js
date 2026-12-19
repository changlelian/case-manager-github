import test from 'node:test'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

test('visible poll pauses when hidden, resumes immediately and waits for an active request', async t => {
  const dom = new JSDOM('<div id="app"></div>', { pretendToBeVisual: true })
  const { document } = dom.window
  for (const key of ['window', 'document', 'SVGElement', 'Element']) globalThis[key] = dom.window[key]
  t.after(() => {
    dom.window.close()
    for (const key of ['window', 'document', 'SVGElement', 'Element']) delete globalThis[key]
  })
  const { createApp, h } = await import('vue')
  const { useVisiblePoll } = await import('../src/views/automation/useVisiblePoll.js')
  let timer, release, calls = 0
  t.mock.method(globalThis, 'setInterval', callback => { timer = callback; return 1 })
  t.mock.method(globalThis, 'clearInterval', () => { timer = null })
  const visible = value => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: !value })
    document.dispatchEvent(new dom.window.Event('visibilitychange'))
  }
  const app = createApp({ setup() {
    useVisiblePoll(2000, () => {
      calls++
      return new Promise(resolve => { release = resolve })
    })
    return () => h('div')
  } })
  app.mount('#app')
  assert.equal(calls, 1)
  timer()
  assert.equal(calls, 1)
  visible(false)
  assert.equal(timer, null)
  visible(true)
  assert.equal(calls, 1)
  release()
  await Promise.resolve()
  assert.equal(calls, 2)
  release()
  await Promise.resolve()
  visible(false)
  visible(true)
  assert.equal(calls, 3)
  app.unmount()
  visible(true)
  assert.equal(timer, null)
  release()
})

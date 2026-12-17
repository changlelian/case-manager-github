import test from 'node:test'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'
import { isRunnerInput } from '../runnerBuild.js'
import { runnerDownloadError, startRunnerDownload } from '../src/views/automation/runnerDownload.js'

test('runner watcher only schedules builds for packaged inputs', () => {
  for (const input of ['run.mjs', 'package-lock.json', 'package.json', 'WindowBridge.cs', 'port-simulator.html',
    'desktop/worker.mjs', 'desktop/index.html', 'desktop/view.js', 'desktop/main.cjs', 'desktop/style.css',
    'desktop/build.py', 'desktop/verify.py', 'desktop/launcher/main.go']) {
    assert.equal(isRunnerInput(input), true, input)
  }
  for (const input of ['run.test.mjs', 'desktop/desktop.test.mjs', 'README.md', 'automation-node.json',
    'node_modules/example/index.mjs', 'build', 'dist/windows-x64.bin', 'midscene_run/report/log.html']) {
    assert.equal(isRunnerInput(input), false, input)
  }
})

test('native runner download posts the short-lived code once without leaving credentials in the URL or DOM', t => {
  const dom = new JSDOM('<body></body>', { url: 'http://localhost:5173/automation/execution-nodes' })
  globalThis.document = dom.window.document
  t.after(() => {
    dom.window.close()
    delete globalThis.document
  })
  const submissions = []
  dom.window.HTMLFormElement.prototype.submit = function () {
    assert.ok(this.isConnected)
    assert.equal(this.method, 'post')
    assert.equal(this.action, 'http://localhost:5173/api/automation/execution-nodes/8/download/')
    assert.equal(this.target, document.querySelector('iframe').name)
    submissions.push(Object.fromEntries(new dom.window.FormData(this)))
  }
  assert.throws(() => startRunnerDownload(8, 'windows', null, assert.fail))
  startRunnerDownload(8, 'windows', 'code-one', assert.fail)
  startRunnerDownload(8, 'linux', 'code-two', assert.fail)
  assert.equal(document.querySelectorAll('iframe').length, 1)
  assert.equal(document.querySelector('form'), null)
  assert.deepEqual(submissions, [{ host: 'windows', download_code: 'code-one' },
    { host: 'linux', download_code: 'code-two' }])
})

test('download errors distinguish missing bundles, deployment, permission and network issues', () => {
  assert.equal(runnerDownloadError({ response: { data: { detail: '打包中' }, status: 503 } }), '打包中')
  assert.equal(runnerDownloadError({ response: { data: ['节点已停用。'], status: 400 } }), '节点已停用。')
  assert.match(runnerDownloadError({ response: { status: 404 } }), /版本/)
  assert.match(runnerDownloadError({ response: { status: 403 } }), /403/)
  assert.match(runnerDownloadError({ code: 'ECONNABORTED' }), /超时/)
})

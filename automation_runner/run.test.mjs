import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { gzipSync, gunzipSync } from 'node:zlib'
import { createServer } from 'node:http'
import sharp from 'sharp'
import { buildClaim, parseRunnerConfig, platformApi, runTask } from './run.mjs'
import { executeDesktopCase } from './executors.mjs'
import { nativeFormat } from './midscene-test.mjs'

test('desktop runners accept old and new configs but only claim by project and target', () => {
  const base = { platformUrl: 'http://localhost:5173', project: 47, engine: 'midscene-desktop', targetName: 'Demo' }
  for (const raw of [base, { ...base, version: 85, softwareVersion: 'old', device: 3 }]) {
    const config = parseRunnerConfig(raw)
    const claim = buildClaim(config)
    assert.equal(claim.project, 47)
    assert.equal(claim.engine, 'midscene-desktop')
    assert.equal(claim.midscene_test, nativeFormat)
    assert.equal(claim.page_recovery, true)
    assert.equal(claim.goal_preparation, true)
    assert.equal(claim.midscene_restart_retry, true)
    assert.equal(claim.sensor_preparation, true)
    assert.equal(claim.skill_connection, true)
    assert.equal('version' in claim, false)
    assert.equal('device' in claim, false)
    assert.equal('softwareVersion' in config, false)
  }
  assert.throws(() => parseRunnerConfig({ ...base, project: undefined }), /项目/)
  assert.throws(() => parseRunnerConfig({ ...base, targetName: '' }), /窗口/)
  const windowsLaunch = { path: 'D:\\Tracking\\client.exe' }
  assert.deepEqual(buildClaim({ ...base, windowsLaunch }).windows_launch, windowsLaunch)
})

test('simulator claims without a version and Android retains its bound target', () => {
  for (const legacy of [{}, { version: 85, softwareVersion: 'v1' }]) {
    const simulator = parseRunnerConfig({ platformUrl: 'http://localhost:5173', engine: 'simulator', project: 47, ...legacy })
    assert.deepEqual(JSON.parse(JSON.stringify(buildClaim(simulator))), { engine: 'simulator', project: 47 })
    assert.equal('softwareVersion' in simulator, false)
  }
  const target = { project: 47, serial: 'test-1', package: 'com.example.test' }
  const android = buildClaim({ engine: 'midscene-android', target })
  assert.deepEqual(android.target, target)
  assert.equal(android.sensor_preparation, false)
  assert.equal(android.skill_connection, false)
  assert.equal(android.page_recovery, true)
  assert.equal(android.goal_preparation, true)
  assert.equal(android.skill_preparation, true)
  assert.equal('version' in android, false)
})

test('runner uses the platform that issued the session even with an old local config', () => {
  const local = 'http://localhost:5173'
  const origin = 'https://platform.example:8443'
  assert.equal(platformApi(origin, local).href, origin + '/api/automation/')
  assert.equal(platformApi(origin).href, origin + '/api/automation/')
  assert.equal(platformApi(undefined, local).href, local + '/api/automation/')
  assert.equal(platformApi('', local).href, local + '/api/automation/')
})

test('an invalid command URL fails before contacting the configured platform', () => {
  for (const url of ['file:///runner', 'https://user@platform.example', 'invalid']) {
    assert.throws(() => platformApi(url, 'http://localhost:5173'))
  }
})

function sample(id) {
  const yaml = [
    'beforeEach:', '  - aiAssert: 页面就绪', 'cases:', '  - name: "#' + id + ' · 编辑"',
    '    steps:', '      - aiTap: 保存', '      - aiAssert: 已保存',
  ].join('\n')
  return {
    id, title: '编辑', module: '设置', policy: { verification: 'final' }, preconditions: '页面就绪',
    actions: ['点击保存'], expected: '已保存', skills: [{ kind: 'module', body: '测试模块' }],
    yaml_format: nativeFormat, yaml_step_sizes: [2], midscene_yaml: yaml,
    yaml_sha256: createHash('sha256').update(yaml).digest('hex'),
  }
}

// Exercise the real claim-to-report loop and YAML parser with no network or device.
async function run({ strategy = 'restart', android, outcome, closeFailure, verifyFailure, cancelled, manual,
  modelError, preparationTimeout, visionAt, single, alwaysFail, blockedFirst, stopRetry, intercept } = {}) {
  const log = []
  const events = [], reports = []
  const image = await sharp({ create: { width: 60, height: 40, channels: 3, background: 'white' } }).jpeg().toBuffer()
  let finish, generation = 0
  const config = android ? { engine: 'midscene-android', target: { package: 'com.example.app' } }
    : { engine: 'midscene-desktop', windowsLaunch: { path: 'client.exe' } }
  const task = { id: 1, cases: single ? [sample(1)] : [sample(1), sample(2)], failure_strategy: strategy,
    vision_model: { name: 'offline', family: 'qwen3' } }
  if (visionAt) task.cases[0].policy.preparation = { max_actions: 3, timeout_seconds: 15 }
  const create = async (target, options) => {
    const current = ++generation
    const agent = {
      setAIContext() { log.push('context' + current) },
      async aiAssert(prompt) {
        log.push(prompt + current)
        if (prompt === visionAt && (current === 1 || alwaysFail)) {
          await options.createOpenAIClient(null, { timeout: 1000 }).chat.completions.create({})
        }
        return { pass: prompt === '页面就绪' ? !(blockedFirst && current === 1) : !alwaysFail && current >= 2 }
      },
      async aiTap() { log.push('tap' + current) },
    }
    return {
      async verify() {
        log.push('ready' + current)
        if (verifyFailure && current > 1) throw new Error('无法确认窗口')
      },
      async closeForRestart() { log.push('terminate') },
      async close() { log.push('release' + current) },
      async screenshot() { return image },
      async takeReport(result) {
        return result && gzipSync(JSON.stringify({ sdkVersion: '1.19.2', executions: [{ name: result.outcome, tasks: [] }] }))
      },
      nativeSession() { return { agent, targetName: '离线窗口' } },
      async execute(item, record, signal, onPreparation, retry) {
        log.push('case' + item.id)
        if (preparationTimeout && item.id === 1) {
          onPreparation(signal)
          try {
            await options.createOpenAIClient(null, { timeout: 1000 }).chat.completions.create({})
          } finally {
            onPreparation(undefined)
          }
        }
        if (modelError) await options.createOpenAIClient(null, { timeout: 1000 }).chat.completions.create({})
        if (outcome) return item.id === 1 ? { outcome, unsettled: outcome === 'pending', actual: '操作已暂停' }
          : { outcome: 'passed' }
        return executeDesktopCase(agent, '离线窗口', item, record, signal, { retry, onPreparation })
      },
    }
  }
  await runTask(config, task, {
    createDesktop: create,
    createAndroid: (target, open, options) => create(target, options),
    async startWindowsApp() {
      log.push('start')
      return { async closeForRestart() {
        log.push('close')
        if (closeFailure) throw new Error('有未保存的内容')
      } }
    },
    async request(config, path, data) {
      const response = await intercept?.(path, data)
      if (response) return response
      if (path.endsWith('/vision/')) throw new Error(preparationTimeout ? '单次请求超时' : '模型离线')
      if (path.includes('/report/')) {
        log.push('report' + path.split('/').at(-2))
        reports.push(JSON.parse(gunzipSync(data)))
      }
      if (data.operation === 'finish') finish = data
      if (data.event) {
        events.push(data.event)
        if (stopRetry && data.event.step === '首次执行结果') return { stop_case_id: data.event.case_id }
        log.push(data.event.is_result ? 'result:' + data.event.outcome : data.event.step)
        if (cancelled && data.event.step === '准备重启软件') return { status: 'cancelling' }
        if (manual && data.event.is_result) return { case_outcome: 'stopped' }
      }
      return { status: data.operation === 'finish' ? 'completed' : 'running' }
    },
  })
  return { log, finish, events, reports }
}

const disconnected = () => new TypeError('fetch failed', {
  cause: Object.assign(new Error('other side closed'), { code: 'UND_ERR_SOCKET' }),
})

test('lost poll, event and finish replies retry only delivery, preserving the event sequence', async () => {
  const lost = new Map()
  const { events, log, finish } = await run({ single: true, outcome: 'passed', intercept(path, data) {
    if (!['poll', 'finish'].includes(data.operation) && !data.event?.is_result) return
    if (!lost.has(data.operation)) {
      lost.set(data.operation, JSON.stringify(data))
      throw disconnected()
    }
    assert.equal(JSON.stringify(data), lost.get(data.operation))
  } })
  assert.equal(lost.size, 3)
  assert.equal(finish.message, '')
  assert.equal(log.filter(s => s === 'case1').length, 1)
  assert.equal(events.filter(e => e.is_result).length, 1)
  assert.ok(events.some(e => e.step === '通信恢复' && e.actual.includes('UND_ERR_SOCKET')))
})

test('control loss is bounded and reports the failing channel without starting the app', async () => {
  let polls = 0
  const { log, finish } = await run({ intercept(path, data) {
    if (data.operation === 'poll') { polls++; throw disconnected() }
  } })
  assert.equal(polls, 3)
  assert.ok(!log.includes('start'))
  assert.match(finish.message, /任务状态.*UND_ERR_SOCKET.*重试 2 次/)
})

test('manual stop during reconnection prevents resending the screenshot', async () => {
  let calls = 0
  const { log, finish } = await run({ single: true, modelError: true, strategy: 'retry', intercept(path, data) {
    if (path.endsWith('/vision/')) { calls++; throw disconnected() }
    if (calls && data.operation === 'poll') return { status: 'cancelling' }
  } })
  assert.equal(calls, 1)
  assert.match(finish.message, /手动停止/)
  assert.ok(!log.includes('close'))
})

test('vision retries respect a per-case stop and do not mask authorization errors', async () => {
  for (const manual of [false, true]) {
    let calls = 0
    const { events, finish } = await run({ single: true, modelError: true, intercept(path, data) {
      if (path.endsWith('/vision/')) {
        calls++
        if (manual) throw disconnected()
        throw Object.assign(new Error('HTTP 403'), { status: 403 })
      }
      if (calls && data.operation === 'poll') return { status: 'running', stop_case_id: 1 }
    } })
    assert.equal(calls, 1)
    if (manual) assert.equal(events.find(e => e.is_result).outcome, 'stopped')
    else assert.equal(finish.message, 'HTTP 403')
  }
})

test('a dropped response and retryable HTTP 400 resend the same frame without replaying the case', async t => {
  const frames = [], events = []
  let cases = 0, finish
  const server = createServer(async (req, res) => {
    const chunks = []
    for await (const part of req) chunks.push(part)
    const body = JSON.parse(Buffer.concat(chunks))
    if (req.url.endsWith('/vision/')) {
      frames.push(body)
      if (frames.length === 1) return req.socket.destroy()
      if (frames.length === 2) {
        res.writeHead(400, { 'Content-Type': 'application/json' })
        return res.end(JSON.stringify({ detail: '连接被重置', retryable: true }))
      }
      return res.end(JSON.stringify({ choices: [{ message: { content: 'OK' } }] }))
    }
    if (body.operation === 'event') events.push(body.event)
    if (body.operation === 'finish') finish = body
    res.end(JSON.stringify({ status: finish ? 'completed' : 'running' }))
  })
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  t.after(() => server.close())
  const config = { engine: 'midscene-desktop', windowsLaunch: { path: 'fake.exe' },
    api: platformApi('http://127.0.0.1:' + server.address().port), nodeToken: 'offline' }
  await runTask(config, { id: 7, cases: [sample(1)], lease: 'fake-lease', failure_strategy: 'retry',
    vision_model: { name: 'offline', family: 'qwen3' } }, {
    startWindowsApp: async () => null,
    createDesktop: async (_, options) => ({
      async verify() {}, async close() {}, async screenshot() {},
      async execute() {
        cases++
        const client = options.createOpenAIClient(null, { timeout: 8000 })
        const result = await client.chat.completions.create({ messages: [{ image: 'A'.repeat(3500000) }] })
        return { passed: result.choices[0].message.content === 'OK' }
      },
    }),
  })
  assert.equal(frames.length, 3)
  assert.deepEqual(frames[1], frames[0])
  assert.deepEqual(frames[2], frames[0])
  assert.equal(cases, 1)
  assert.equal(finish.message, '')
  assert.deepEqual(events.filter(e => e.is_result).map(e => e.outcome), ['passed'])
  assert.ok(events.some(e => e.step === '通信恢复' && /视觉模型.*连接被重置.*重试 2 次/.test(e.actual)))
})

test('Midscene recovers after two transport errors during assertion without a second tap', { timeout: 30000 }, async () => {
  const { ComputerAgent } = await import('@midscene/computer')
  const { WindowDevice } = await import('./window-device.mjs')
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  let taps = 0, models = 0, afterTap = 0, finish
  const events = []
  const device = new WindowDevice({}, {
    async request(command) {
      if (command.op === 'tap') taps++
      return { width: 400, height: 300, image }
    },
    close() {},
  })
  const task = { id: 42, cases: [sample(1)], failure_strategy: 'retry', vision_model: { name: 'offline', family: 'qwen3' } }
  await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'fake.exe' } }, task, {
    startWindowsApp: async () => null,
    createDesktop: async (_, options) => {
      const agent = new ComputerAgent(device, { generateReport: false, ...options })
      return {
        async verify() {}, async close() { await agent.destroy() }, async screenshot() {},
        execute(item, record, signal, onPreparation, retry, waitForControl) {
          return executeDesktopCase(agent, '离线窗口', item, record, signal, { device, onPreparation, retry, waitForControl })
        },
      }
    },
    async request(_, path, data) {
      if (path.endsWith('/vision/')) {
        if (taps && ++afterTap <= 2) throw disconnected()
        const content = ++models === 2 ? '{"bbox_2d":[20,200,100,460]}'
          : '<observation>正常</observation><data-json>{"result":true}</data-json>'
        return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content } }] }
      }
      if (data.event) events.push(data.event)
      if (data.operation === 'finish') finish = data
      return { status: 'running' }
    },
  })
  assert.equal(taps, 1)
  assert.equal(afterTap, 3)
  assert.equal(finish.message, '')
  assert.deepEqual(events.filter(e => e.is_result).map(e => e.outcome), ['passed'])
  assert.ok(events.some(e => e.step === '通信恢复' && /UND_ERR_SOCKET.*重试 2 次/.test(e.actual)))
})

test('native retry on the last case restarts, rebinds Skill and runs beforeEach and step one again', async () => {
  for (const android of [false, true]) {
    const { log, events, reports, finish } = await run({ strategy: 'retry', single: true, android })
    assert.equal(finish.message, '')
    assert.deepEqual(log.filter(s => /^(case|ready|context|页面|tap|result:|report)/.test(s)), [
      'ready1', 'case1', 'context1', '页面就绪1', 'tap1', 'ready2', 'context2', '页面就绪2', 'tap2', 'result:passed', 'report1',
    ])
    assert.equal(events.find(e => e.step === '首次执行结果').outcome, 'failed')
    assert.match(events.find(e => e.step === '重启软件完成').actual, android ? /terminate → launch/ : /CloseBoundWindow → LaunchBoundWindow/)
    assert.equal(events.filter(e => e.is_result).length, 1)
    assert.deepEqual(reports[0].executions.map(e => e.name), ['首次 · failed', '重试 · passed'])
    assert.ok(events.some(e => e.step === '重试 · 步骤 1 · aiTap'))
  }
})

test('transient model failures resend the same inference without replaying UI on either platform', async () => {
  for (const android of [true, false]) {
    let calls = 0, payload
    const { log, events, finish } = await run({ strategy: 'continue', android, single: true, visionAt: '已保存',
      intercept(path, data) {
        if (!path.endsWith('/vision/')) return
        payload ??= data.completion
        assert.equal(data.completion, payload)
        calls++
        if (calls === 1) throw Object.assign(new Error('连接重置'), { status: 400, retryable: true })
        if (calls === 2) throw Object.assign(new Error('视觉模型单次请求超时（30 秒）。'), { status: 400 })
        if (calls === 3) throw disconnected()
        return { choices: [] }
      } })
    assert.equal(calls, 4)
    assert.equal(finish.message, '')
    assert.deepEqual(log.filter(s => s.startsWith('tap')), ['tap1'])
    assert.ok(events.some(e => e.step === '模型通信重试' && e.actual.includes('连接重置')))
    assert.ok(events.some(e => e.step === '通信恢复' && e.actual.includes('重试 3 次')))
  }
})

test('rejected requests cannot loop application restarts', async () => {
  for (const [status, message, restarts, retryable] of [
    [400, '无法连接视觉模型服务。', 0, false],
    [400, '视觉模型额度已耗尽', 0, false],
    [400, '模型配置错误', 0, false], [401, 'invalid key', 0],
    [400, '视觉模型鉴权失败', 0], [403, 'forbidden', 0], [404, 'expired', 0], [409, 'stopped', 0],
  ]) {
    const { events, log } = await run({ strategy: 'retry', single: true, visionAt: '页面就绪', alwaysFail: true,
      intercept(path) {
        if (path.endsWith('/vision/')) throw Object.assign(new Error(message), { status, retryable })
      } })
    assert.equal(log.filter(s => s === 'close').length, restarts)
    assert.equal(events.filter(e => e.is_result).length, 1)
    assert.ok(!log.some(s => s.startsWith('tap')))
  }
})

test('a second failure is final and a blocked prerequisite is retried from the start', async () => {
  const failed = await run({ strategy: 'retry', single: true, alwaysFail: true })
  assert.deepEqual(failed.log.filter(s => s.startsWith('result:')), ['result:failed'])
  assert.equal(failed.log.filter(s => s === 'start').length, 2)
  const blocked = await run({ strategy: 'retry', blockedFirst: true })
  assert.ok(!blocked.log.includes('tap1'))
  assert.ok(blocked.log.indexOf('页面就绪2') < blocked.log.indexOf('tap2'))
  assert.deepEqual(blocked.log.filter(s => s.startsWith('result:')), ['result:passed', 'result:passed'])
})

test('a stop prevents retry, and failed app restart never runs another attempt or case', async () => {
  const stopped = await run({ strategy: 'retry', single: true, stopRetry: true })
  assert.ok(stopped.log.includes('result:stopped'))
  assert.ok(!stopped.log.includes('close'))
  for (const options of [{ closeFailure: true }, { verifyFailure: true }]) {
    const { log, finish } = await run({ strategy: 'retry', ...options })
    assert.equal(finish.requires_review, true)
    assert.equal(log.includes('case2'), false)
    assert.equal(log.includes('tap2'), false)
  }
})

test('each case has an independent budget and a failed retry leaves the next case a new session', async () => {
  const { log, events, reports } = await run({ strategy: 'retry', alwaysFail: true })
  assert.deepEqual(log.filter(s => s.startsWith('tap')), ['tap1', 'tap2', 'tap3', 'tap4'])
  assert.deepEqual(events.filter(e => e.is_result).map(e => [e.case_id, e.outcome]), [[1, 'failed'], [2, 'failed']])
  assert.equal(reports.length, 2)
  assert.ok(reports.every(report => report.executions.length === 2))
})

test('a rejected report upload preserves the verdict and allows the next case', async () => {
  let rejected = false
  const { log, reports } = await run({
    strategy: 'continue', outcome: 'passed',
    intercept(path) {
      if (path.endsWith('/report/1/')) {
        rejected = true
        throw new Error('HTTP 413')
      }
    },
  })
  assert.ok(rejected)
  assert.deepEqual(log.filter(s => /^(case|result:|report)/.test(s)),
    ['case1', 'result:passed', 'case2', 'result:passed', 'report2'])
  assert.equal(reports.length, 1)
})

test('save failure and report before restart, then run a fresh Agent and beforeEach', async () => {
  const { log, finish } = await run()
  assert.deepEqual(log.filter(s => /^(case|ready|context|页面|result|report|start|release|close|重启)/.test(s)), [
    'start', 'ready1', 'case1', 'context1', '页面就绪1', 'result:failed', 'report1', 'release1', 'close',
    'start', 'ready2', '重启软件完成', 'case2', 'context2', '页面就绪2', 'result:passed', 'report2', 'release2',
  ])
  assert.equal(finish.message, '')
})

test('Android restarts after a blocked prerequisite and does not touch desktop processes', async () => {
  const { log } = await run({ android: true, outcome: 'blocked' })
  assert.deepEqual(log.filter(s => /^(terminate|ready|case|start|close)/.test(s)), ['ready1', 'case1', 'terminate', 'ready2', 'case2'])
})

test('no restart on pass, manual stop, cancellation, model failure, last case or default strategy', async () => {
  for (const options of [{ outcome: 'passed' }, { manual: true }, { cancelled: true },
    { modelError: true }, { preparationTimeout: true }, { strategy: 'continue' }]) {
    const { log, finish } = await run(options)
    assert.equal(log.includes('close'), false)
    assert.equal(log.includes('case2'), !options.cancelled && !options.modelError)
    if (options.modelError) assert.match(finish.message, /模型离线/)
    if (options.preparationTimeout) assert.ok(log.includes('跳过重启'))
  }
  const { log } = await run({ outcome: 'error' })
  assert.equal(log.filter(s => s === 'close').length, 1)
  assert.ok(log.includes('case2'))
})

test('stop policy, uncertain or pending action, failed close and failed relaunch interrupt the plan', async () => {
  for (const options of [{ strategy: 'stop' }, { outcome: 'uncertain' }, { outcome: 'pending' },
    { closeFailure: true }, { verifyFailure: true }]) {
    const { log, finish } = await run(options)
    assert.equal(log.includes('case2'), false)
    assert.equal(finish.requires_review, true)
    assert.equal(log.includes('重启软件失败'), !!(options.closeFailure || options.verifyFailure))
    if (!options.verifyFailure) assert.equal(log.includes('ready2'), false)
  }
})

test('script dispatch bypasses model and does not replay a failed script', async () => {
  const events = []
  let calls = 0
  await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'fake.exe' } }, {
    id: 12, lease: 'fake', failure_strategy: 'retry',
    cases: [{ id: 23, script: { key: 'case-1', commit: 'a'.repeat(40), file: 'cases/sample.yaml' } }],
  }, {
    request: async (_, path, data) => {
      if (data.event) events.push(data.event)
      return { status: 'running' }
    },
    runScript: async () => { calls++; return { outcome: 'failed', actual: '脚本断言失败' } },
  })
  assert.equal(calls, 1)
  assert.equal(events.at(-1).outcome, 'failed')
  assert.equal(events.at(-1).case_id, 23)
  assert.equal(events.at(-1).is_result, true)
})

test('script selector and report fail closed', async () => {
  const { selector, verdict } = await import('./script-engine.mjs')
  const script = { key: 'case-48357', name: '创建', file: 'cases/lib/test.yaml', commit: 'a'.repeat(40) }
  assert.equal(selector(script), '48357')
  assert.throws(() => selector({ ...script, key: 'case-1,2' }))
  assert.throws(() => selector({ ...script, file: 'cases/../outside.yaml' }))
  const item = { status: 'success', name: script.name, sourcePath: script.file }
  const summary = { status: 'success', projects: [{ cases: [item] }] }
  assert.equal(verdict(summary, script, 0).outcome, 'passed')
  assert.equal(verdict(summary, script, 1).outcome, 'error')
  summary.projects[0].cases.push(item)
  assert.throws(() => verdict(summary, script, 0))
})

test('mixed task switches at case boundaries without passing script through AI', async () => {
  const trace = [], results = []
  const script = { key: 'case-77', file: 'cases/demo.yaml', commit: 'a'.repeat(40) }
  await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'fake.exe' } }, {
    id: 9, cases: [sample(1), { id: 2, script }, sample(3)], lease: 'fake',
    vision_model: { name: 'offline', family: 'qwen3' },
  }, {
    request: async (_, path, data) => {
      if (data.event?.is_result) results.push(data.event.case_id)
      return { status: 'running' }
    },
    startWindowsApp: async () => ({ close: async () => trace.push('close') }),
    createDesktop: async () => ({
      verify: async () => {}, close: async () => {}, screenshot: async () => undefined,
      execute: async item => { trace.push(item.id); return { passed: true } },
    }),
    runScript: async () => { trace.push('script'); return { outcome: 'passed' } },
  })
  assert.deepEqual(trace, [1, 'close', 'script', 3, 'close'])
  assert.deepEqual(results, [1, 2, 3])
})

test('report a filtered script without leaking raw process output', async () => {
  const { missingReport } = await import('./script-engine.mjs')
  const script = { key: 'case-48395' }
  const message = missingReport(script, 1, 'No test cases match sensitive-data').message
  assert.match(message, /未匹配到用例/)
  assert.doesNotMatch(message, /sensitive-data/)
})

async function exerciseHybrid({ outcome = 'failed', stop = false, restartFails = false, ai_fallback = true,
  alreadyClosed = false, aiPassed = true, noModel = false } = {}) {
  const trace = [], events = []
  const script = { key: 'case-77', file: 'cases/demo.yaml', commit: 'a'.repeat(40), ai_fallback }
  let running = !alreadyClosed
  await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'fake.exe' } }, {
    id: 10, cases: [{ ...sample(1), script }], lease: 'fake',
    vision_model: noModel ? null : { name: 'offline', family: 'qwen3' },
  }, {
    request: async (_, path, data) => {
      if (data.event) events.push(data.event)
      if (stop && data.event?.step === '传统脚本执行结果') return { status: 'running', stop_case_id: 1 }
      return { status: 'running' }
    },
    runScript: async () => {
      trace.push('script')
      if (outcome === 'throw') throw new Error('no cases match')
      return { outcome, actual: 'script result' }
    },
    startWindowsApp: async (_, task) => {
      assert.equal(task.failure_strategy, 'restart')
      if (running) return { reused: true, closeForRestart: async () => {
        trace.push('close')
        running = false
        if (restartFails) throw new Error('cannot close')
      } }
      trace.push('launch')
      return { reused: false, close: async () => {} }
    },
    createDesktop: async () => ({
      verify: async () => trace.push('verify'), close: async () => {}, screenshot: async () => undefined,
      execute: async item => {
        assert.equal(item.script, undefined)
        assert.equal(item.preconditions, '页面就绪')
        assert.ok(item.native)
        trace.push('AI')
        return { passed: aiPassed, actual: 'verification' }
      },
    }),
  })
  const results = events.filter(e => e.is_result)
  assert.equal(results.length, 1)
  return { trace, events, result: results[0] }
}

test('hybrid retains script failure and obtains one verdict after fresh AI startup', async () => {
  const { trace, events, result } = await exerciseHybrid()
  assert.deepEqual(trace, ['script', 'close', 'launch', 'verify', 'AI'])
  assert.equal(events.find(e => e.step === '传统脚本执行结果').outcome, 'failed')
  assert.equal(result.outcome, 'passed')
  assert.match(result.actual, /AI 接管/)
  const missing = await exerciseHybrid({ outcome: 'throw', alreadyClosed: true, aiPassed: false })
  assert.deepEqual(missing.trace, ['script', 'launch', 'verify', 'AI'])
  assert.equal(missing.result.outcome, 'failed')
})

test('no AI after script success, script-only error, stop or failed restart', async () => {
  for (const options of [{outcome:'passed', noModel:true}, {outcome:'throw', ai_fallback:false}, {stop:true}]) {
    const {trace, result} = await exerciseHybrid(options)
    assert.deepEqual(trace, ['script'])
    assert.equal(result.outcome, options.stop ? 'stopped' : options.ai_fallback === false ? 'error' : 'passed')
  }
  const failed = await exerciseHybrid({restartFails:true})
  assert.deepEqual(failed.trace, ['script','close'])
  assert.equal(failed.result.outcome, 'error')
})

test('streams ordered script steps before exit, drains final evidence, never trusts verdict fields', async () => {
  const { consumeSteps } = await import('./script-engine.mjs')
  const fs = await import('node:fs/promises')
  const { tmpdir } = await import('node:os')
  const { join } = await import('node:path')
  const dir = await fs.mkdtemp(join(tmpdir(), 'script-events-'))
  const rows = []
  const signal = AbortSignal.timeout(4000)
  const write = (n, data) => fs.writeFile(join(dir, n+'.json'), JSON.stringify(data))
  try {
    let done = false
    await write(1,{step:'打开', outcome:'passed', case_id:77, is_result:true, jpeg:'/9j/2f/Z'})
    await consumeSteps(dir, async e => {
      rows.push(e)
      if (rows.length === 1) {
        await write(2,{step:'验证',outcome:'failed',actual:'不是左搭接',jpeg:'bad'})
        done = true
      }
    },signal,()=>done)
    assert.deepEqual(rows.map(e=>e.step), ['脚本 · 打开','脚本 · 验证'])
    assert.equal(rows[0].is_result,false)
    assert.equal(rows[0].case_id,undefined)
    assert.equal(rows[0].screenshot.length,6)
    assert.equal(rows[1].screenshot,undefined)
    assert.equal(rows[1].outcome,'failed')
  } finally { await fs.rm(dir,{recursive:true,force:true}) }
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { gzipSync, gunzipSync } from 'node:zlib'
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
    assert.equal(claim.midscene_restart_retry, true)
    assert.equal(claim.sensor_preparation, true)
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
  modelError, preparationTimeout, single, alwaysFail, blockedFirst, stopRetry } = {}) {
  const log = []
  const events = [], reports = []
  const image = await sharp({ create: { width: 60, height: 40, channels: 3, background: 'white' } }).jpeg().toBuffer()
  let finish, generation = 0
  const config = android ? { engine: 'midscene-android', target: { package: 'com.example.app' } }
    : { engine: 'midscene-desktop', windowsLaunch: { path: 'client.exe' } }
  const task = { id: 1, cases: single ? [sample(1)] : [sample(1), sample(2)], failure_strategy: strategy,
    vision_model: { name: 'offline', family: 'qwen3' } }
  const create = async (target, options) => {
    const current = ++generation
    const agent = {
      setAIContext() { log.push('context' + current) },
      async aiAssert(prompt) {
        log.push(prompt + current)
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

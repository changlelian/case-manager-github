import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { platformApi, runTask } from './run.mjs'
import { executeDesktopCase } from './executors.mjs'
import { nativeFormat } from './midscene-test.mjs'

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
  modelError, preparationTimeout } = {}) {
  const log = []
  let finish, generation = 0
  const config = android ? { engine: 'midscene-android', target: { package: 'com.example.app' } }
    : { engine: 'midscene-desktop', windowsLaunch: { path: 'client.exe' } }
  const task = { id: 1, cases: [sample(1), sample(2)], failure_strategy: strategy,
    vision_model: { name: 'offline', family: 'qwen3' } }
  const create = async (target, options) => {
    const current = ++generation
    const agent = {
      setAIContext() { log.push('context' + current) },
      async aiAssert(prompt) {
        log.push(prompt + current)
        return { pass: prompt === '页面就绪' || current === 2 }
      },
      async aiTap() {},
    }
    return {
      async verify() {
        log.push('ready' + current)
        if (verifyFailure && current > 1) throw new Error('无法确认窗口')
      },
      async closeForRestart() { log.push('terminate') },
      async close() { log.push('release' + current) },
      async screenshot() { return Buffer.from('offline') },
      async takeReport(result) { return result && Buffer.from('report') },
      async execute(item, record, signal, flow, onPreparation) {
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
        return executeDesktopCase(agent, '离线窗口', item, record, signal)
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
      if (path.includes('/report/')) log.push('report' + path.split('/').at(-2))
      if (data.operation === 'finish') finish = data
      if (data.event) {
        log.push(data.event.is_result ? 'result:' + data.event.outcome : data.event.step)
        if (cancelled && data.event.step === '准备重启软件') return { status: 'cancelling' }
        if (manual && data.event.is_result) return { case_outcome: 'stopped' }
      }
      return { status: data.operation === 'finish' ? 'completed' : 'running' }
    },
  })
  return { log, finish }
}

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

import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { ComputerAgent } from '@midscene/computer'
import { AndroidAgent } from '@midscene/android'
import { AppDevice } from './android.mjs'
import { executeDesktopCase } from './executors.mjs'
import { nativeFormat, readNativeCase } from './midscene-test.mjs'
import { platformModelOptions } from './platform-model.mjs'
import { WindowDevice } from './window-device.mjs'
import { runTask } from './run.mjs'

const limits = { max_actions: 3, timeout_seconds: 90 }
const screen = async background => (await sharp({ create: { width: 320, height: 200, channels: 3, background } })
  .jpeg().toBuffer()).toString('base64')
const frames = await Promise.all(['white', 'skyblue', 'orange'].map(screen))

function sample({ setup = false, recovery = limits, id = 42 } = {}) {
  const source = [
    ...(setup ? ['beforeEach:', '  - aiAssert: 已就绪'] : []),
    'cases:', '  - name: "#' + id + ' · 查看客户"', '    steps:', '      - aiTap: 查询', '      - aiAssert: 显示结果',
  ].join('\n')
  return {
    id, title: '查看客户', module: '客户管理', actions: ['点击查询'], expected: '显示结果',
    skills: [{ kind: 'module', module: '客户管理', body: '查询入口在右侧' }], test_data: '仅正式步骤可见',
    policy: { verification: 'final', page_recovery: recovery, ready_condition: setup ? ['已就绪'] : [] },
    preconditions: '', yaml_format: nativeFormat, yaml_step_sizes: [2], midscene_yaml: source,
    yaml_sha256: createHash('sha256').update(source).digest('hex'),
  }
}

function simulate(actions = [], options = {}) {
  const events = [], log = [], contexts = []
  const controller = new AbortController()
  const device = {
    guardsActions: true,
    async checkWindow() { assert.ok(!options.android) },
    async guardApp() { assert.ok(options.android); await options.checkApp?.() },
  }
  const agent = {
    setAIContext(key, value) { contexts.push(value) },
    async aiAct(prompt, { abortSignal }) {
      log.push('Midscene 恢复')
      const next = actions.shift()
      if (typeof next === 'function') return next(abortSignal)
      for (const name of next ?? []) {
        await device.beforeDispatch()
        log.push(name)
      }
    },
    async aiTap(value) { log.push(value) },
    async aiAssert(value) { log.push(value); return { pass: options.pass !== false } },
  }
  return { log, events, contexts, agent, device, controller,
    async run(item = sample(), retry) {
      const row = await readNativeCase(item, Boolean(options.android))
      return executeDesktopCase(agent, '离线窗口', row, e => events.push(e), controller.signal,
        { device, retry, waitForControl: options.waitForControl })
    } }
}

test('only Midscene restores the page, with the upcoming case and Skill, before YAML readiness', async () => {
  const f = simulate([['知道了', '×']])
  const result = await f.run(sample({ setup: true }))
  assert.ok(result.passed, result.actual)
  assert.deepEqual(f.log, ['Midscene 恢复', '知道了', '×', '已就绪', '查询', '显示结果'])
  assert.match(f.contexts[1], /查看客户.*点击查询/)
  assert.match(f.contexts[1], /查询入口在右侧/)
  assert.doesNotMatch(f.contexts[1], /仅正式步骤可见/)
  assert.equal(f.contexts[0], f.contexts[2])
  assert.equal(f.events.filter(e => e.step.startsWith('页面恢复')).length, 1)
  assert.match(f.events[0].actual, /2 次/)
  assert.equal(f.device.beforeDispatch, undefined)
})

test('a ready page needs no action, and disabled recovery makes no extra model call', async () => {
  for (const android of [true, false]) {
    const f = simulate([], { android })
    assert.ok((await f.run()).passed)
    assert.deepEqual(f.log, ['Midscene 恢复', '查询', '显示结果'])
    const disabled = simulate([], { android })
    assert.ok((await disabled.run(sample({ recovery: null }))).passed)
    assert.deepEqual(disabled.log, ['查询', '显示结果'])
  }
})

test('without retry, blocked page recovery stops before the first YAML step', async () => {
  for (const [actions, options, reason] of [
    [[() => { throw new Error('存在未保存的修改') }], {}, /未保存/],
    [[['收起菜单', '关闭']], {}, /上限/],
    [[['关闭']], { android: true, checkApp: () => { throw new Error('前台应用已改变') } }, /前台应用/],
  ]) {
    const f = simulate(actions, options)
    const result = await f.run(sample({ recovery: { ...limits, max_actions: 1 } }))
    assert.equal(result.outcome, 'blocked')
    assert.equal(result.unsettled, true)
    assert.match(result.actual, reason)
    assert.equal(f.events.at(-1).outcome, 'blocked')
    assert.ok(!f.log.includes('关闭') && !f.log.includes('查询'))
    assert.equal(f.device.beforeDispatch, undefined)
    assert.equal(f.contexts[0], f.contexts.at(-1))
  }
})

test('blocked recovery shares one native retry with beforeEach and formal steps', async () => {
  const block = () => { throw new Error('无法确认弹窗') }
  for (const second of ['pass', 'blocked', 'failed']) {
    let restarts = 0
    const first = simulate([block])
    const next = simulate(second === 'blocked' ? [block] : [['关闭']], { pass: second !== 'failed' })
    const result = await first.run(sample({ setup: second !== 'failed' }), { allowed: () => true,
      restart: async failure => {
        assert.equal(failure.outcome, 'blocked')
        assert.equal(first.device.beforeDispatch, undefined)
        restarts++
        return { agent: next.agent, device: next.device, targetName: '重启窗口' }
      } })
    assert.equal(restarts, 1)
    assert.deepEqual(first.log, ['Midscene 恢复'])
    assert.equal(first.events[0].step, '页面恢复 · 阻塞')
    assert.ok(!first.events.some(e => e.step.startsWith('首次 · ')))
    if (second === 'pass') {
      assert.equal(result.passed, true)
      assert.deepEqual(next.log, ['Midscene 恢复', '关闭', '已就绪', '查询', '显示结果'])
    } else {
      assert.equal(result.outcome, second)
      assert.equal(Boolean(result.unsettled), second === 'blocked')
    }
    assert.equal(next.device.beforeDispatch, undefined)
  }
})

test('manual stop and timeout do not dispatch a pending action', async () => {
  const f = simulate([['确定']], { waitForControl: () => f.controller.abort() })
  await assert.rejects(f.run(), { name: 'AbortError' })
  assert.ok(!f.log.includes('确定'))
  assert.equal(f.device.beforeDispatch, undefined)
  const slow = simulate([abortSignal => new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, 1800)
    abortSignal.addEventListener('abort', () => { clearTimeout(timer); reject(abortSignal.reason) })
  })])
  const result = await slow.run(sample({ recovery: { ...limits, timeout_seconds: 1 } }))
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /时限/)
  assert.ok(!slow.log.includes('查询'))
})

test('a retry uses the new agent and device for recovery', async () => {
  const first = simulate([], { pass: false })
  const next = simulate([['知道了']])
  const result = await first.run(sample(), { allowed: () => true,
    restart: async () => ({ agent: next.agent, device: next.device, targetName: '重启窗口' }) })
  assert.ok(result.passed, result.actual)
  assert.deepEqual(next.log, ['Midscene 恢复', '知道了', '查询', '显示结果'])
  assert.equal(first.device.beforeDispatch, undefined)
  assert.equal(next.device.beforeDispatch, undefined)
})

test('a failed or manually stopped case cannot make the next case recovery read-only', async () => {
  for (const previous of ['failed', 'stopped']) {
    const f = simulate([['收起遗留菜单']])
    const first = sample({ recovery: null })
    first.policy.failure_recovery = 'preserve'
    const events = []
    const prompts = []
    const restore = f.agent.aiAct
    f.agent.aiAct = async (prompt, options) => {
      prompts.push(prompt)
      return restore(prompt, options)
    }
    let checks = 0
    f.agent.aiAssert = async () => ({ pass: previous === 'stopped' || ++checks > 1 })
    await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'demo.exe' } }, {
      id: 5, vision_model: { name: 'offline', family: 'qwen3' }, failure_strategy: 'continue',
      cases: [first, sample({ id: 43, setup: true })],
    }, {
      async startWindowsApp() {},
      async createDesktop() {
        return {
          async verify() {}, async close() {}, async screenshot() { return Buffer.from(frames[0], 'base64') },
          execute(item, record, signal, onPreparation, retry, waitForControl) {
            return executeDesktopCase(f.agent, '离线测试', item, record, signal, { device: f.device, onPreparation, retry, waitForControl })
          },
        }
      },
      async request(config, path, data) {
        if (data.event) events.push(data.event)
        if (previous === 'stopped' && data.operation === 'start_case' && data.case_id === 42) {
          return { status: 'running', stop_case_id: 42 }
        }
        return { status: 'running' }
      },
    })
    assert.deepEqual(events.filter(e => e.is_result).map(e => [e.case_id, e.outcome]), [[42, previous], [43, 'passed']])
    assert.equal(prompts.length, 1)
    assert.match(prompts[0], /恢复本条用例的起始页面/)
    assert.deepEqual(f.log, [...(previous === 'failed' ? ['查询'] : []), 'Midscene 恢复', '收起遗留菜单', '查询'])
    assert.ok(events.find(e => e.case_id === 43 && e.step === '页面恢复 · aiAct')?.screenshot)
  }
})

test('two consecutive cases on one device: log actual recovery results and keep screenshot evidence', async () => {
  for (const dirty of [false, true]) {
    const f = simulate([[], dirty ? () => { throw new Error('存在未保存的修改') } : ['关闭']])
    const events = []
    let finish, closed = false
    await runTask({ engine: 'midscene-desktop', windowsLaunch: { path: 'demo.exe' } }, {
      id: 5, vision_model: { name: 'offline', family: 'qwen3' }, failure_strategy: 'restart',
      cases: [sample(), sample({ id: 43 })],
    }, {
      async startWindowsApp() { return { close() { closed = true }, closeForRestart() { closed = true } } },
      async createDesktop() {
        return {
          async verify() {}, async close() {}, async screenshot() { return Buffer.from(frames[0], 'base64') },
          execute(item, record, signal, onPreparation, retry, waitForControl) {
            return executeDesktopCase(f.agent, '离线测试', item, record, signal, { device: f.device, onPreparation, retry, waitForControl })
          },
        }
      },
      async request(config, path, data) {
        if (data.event) events.push(data.event)
        if (data.operation === 'finish') finish = data
        return { status: 'running' }
      },
    })
    assert.deepEqual(events.filter(e => e.is_result).map(e => [e.case_id, e.outcome]),
      [[42, 'passed'], [43, dirty ? 'blocked' : 'passed']])
    const recovery = events.filter(e => e.step.startsWith('页面恢复'))
    assert.deepEqual(recovery.map(e => e.outcome), ['passed', dirty ? 'blocked' : 'passed'])
    assert.ok(recovery.every(e => e.screenshot.length > 0))
    assert.equal(f.log.filter(s => s === '查询').length, dirty ? 1 : 2)
    assert.equal(f.log.filter(s => s === '关闭').length, dirty ? 0 : 1)
    assert.equal(finish.requires_review, dirty)
    assert.equal(closed, !dirty)
  }
})

for (const android of [false, true]) {
  const Agent = android ? AndroidAgent : ComputerAgent
  test(Agent.name + ' dismisses only the #73668 warning and keeps Settings for beforeEach', async t => {
    const requests = [], taps = []
    const device = android ? Object.assign(new AppDevice('offline'), {
      async getAdb() { assert.fail('unexpected ADB call') },
      async guardApp() {},
      async size() { return { width: 320, height: 200 } },
      async screenshotBase64() { return 'data:image/jpeg;base64,' + frames[taps.length] },
      async tapPoint(point) { taps.push(point) },
    }) : new WindowDevice({}, {
      async request(command) {
        if (command.op === 'tap') taps.push(command)
        return { width: 320, height: 200, image: frames[taps.length] }
      }, close() {},
    })
    const item = sample({ id: 73668, setup: true })
    item.title = '端口含字母时拒绝连接'
    item.module = '登录与退出'
    item.skills = [{ kind: 'module', module: item.module, body: '保留设置窗口' }]
    item.actions = ['读取工控机IP和端口号']
    item.expected = '端口可读'
    item.preconditions = '设置弹窗位于最上层'
    item.policy.ready_condition = []
    item.policy.preparation = { mode: 'goal', max_actions: 1, timeout_seconds: 10 }
    item.midscene_yaml = [
      'beforeEach:', '  - aiAct: 准备设置弹窗，已满足时不操作', '  - aiAssert: ' + item.preconditions,
      'cases:', '  - name: "#73668 · ' + item.title + '"', '    steps:',
      '      - aiAct: ' + item.actions[0], '      - aiAssert: ' + item.expected,
    ].join('\n')
    item.yaml_sha256 = createHash('sha256').update(item.midscene_yaml).digest('hex')
    const ok = '<observation>可见</observation><data-json>{"result":true}</data-json>'
    const done = '<planning>完成</planning><complete success="true">完成</complete>'
    const target = android ? '端口号验证不正确警告的×' : '端口号验证不正确警告的确定按钮'
    const replies = [
      '<planning>收起提示</planning><log>关闭提示</log><action-type>Tap</action-type>' +
        '<action-param-json>' + JSON.stringify({ locate: { prompt: target, point: [500, 500] } }) + '</action-param-json>',
      done, done, ok, done, ok,
    ]
    const model = platformModelOptions({ name: 'offline', family: 'qwen4' }, async body => {
      requests.push(JSON.stringify(body.messages))
      assert.ok(replies.length)
      return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
    })
    const agent = new Agent(device, { generateReport: false, ...model })
    t.after(() => agent.destroy())
    const events = []
    const result = await executeDesktopCase(agent, '离线测试', item, e => events.push(e),
      new AbortController().signal, { device, checkAndroidApp: device.guardApp })
    assert.ok(result.passed, result.actual)
    assert.equal(requests.length, 6)
    assert.equal(taps.length, 1)
    assert.match(requests[0], /端口含字母时拒绝连接/)
    assert.match(requests[0], /保留设置窗口/)
    assert.doesNotMatch(requests[0], /仅正式步骤可见/)
    assert.doesNotMatch(requests.join('\n'), /独立复核红圈|inModule|只允许一次明确定位/)
    assert.match(requests[2], /仅正式步骤可见/)
    assert.equal(events[2].expected, item.preconditions)
  })
}

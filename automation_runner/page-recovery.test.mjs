import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { ComputerAgent } from '@midscene/computer'
import { executeDesktopCase } from './executors.mjs'
import { nativeFormat, readNativeCase } from './midscene-test.mjs'
import { platformModelOptions } from './platform-model.mjs'
import { WindowDevice } from './window-device.mjs'
import { runTask } from './run.mjs'

const limits = { max_actions: 3, timeout_seconds: 90 }
const ready = { decision: 'ready', reason: '主页面可操作', verified: true }
const dismiss = { decision: 'dismiss', target: '取消', area: '编辑客户', safe: true, clean: true, reason: '空白表单遮挡查询入口' }
const gate = { exact: true, inModule: true, clean: true, safe: true, needed: true }
const screen = async background => (await sharp({ create: { width: 320, height: 200, channels: 3, background } })
  .composite([{ input: { create: { width: 60, height: 24, channels: 3, background: 'black' } }, left: 130, top: 88 }])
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

function simulate(replies, options = {}) {
  const events = [], log = [], contexts = []
  const controller = new AbortController()
  let index = 0
  const device = {
    guardsActions: true,
    async checkWindow() { assert.ok(!options.android) },
    async guardApp() { assert.ok(options.android) },
    async screenshotBase64() { return 'data:image/jpeg;base64,' + frames[index] },
  }
  const agent = {
    setAIContext(key, value) { contexts.push(value) },
    async aiTap(value) {
      if (!device.guardAction) return log.push(value)
      log.push('定位')
      const accept = await device.guardAction('Tap', { locate: { center: [160, 100] } })
      log.push('恢复点击')
      index++
      accept()
    },
    async aiAssert(value) { log.push(value); return { pass: options.pass !== false } },
    createInsight: () => ({ async aiQuery(prompt, opts) {
      log.push(prompt.includes('红圈') ? '复核点击位置' : '检查页面')
      const next = replies.shift()
      return typeof next === 'function' ? next(opts) : next
    } }),
  }
  return { log, events, contexts, agent, device, controller,
    async run(item = sample(), retry) {
      const row = await readNativeCase(item, Boolean(options.android))
      row.native.preservePage = options.preserve
      return executeDesktopCase(agent, '离线窗口', row, e => events.push(e), controller.signal,
        { device, retry, waitForControl: options.waitForControl })
    } }
}

test('no written preconditions: clear a blank dialog and check the new screen before readiness', async () => {
  const f = simulate([dismiss, gate, ready])
  const result = await f.run(sample({ setup: true }))
  assert.equal(result.passed, true, result.actual)
  assert.deepEqual(f.log, ['检查页面', '定位', '复核点击位置', '恢复点击', '检查页面', '已就绪', '查询', '显示结果'])
  assert.match(f.contexts[1], /查看客户.*点击查询/)
  assert.match(f.contexts[1], /查询入口在右侧/)
  assert.doesNotMatch(f.contexts[1], /仅正式步骤可见/)
  assert.equal(f.contexts[0], f.contexts[2])
  assert.ok(f.events[0].screenshot.length && f.events[1].screenshot.length)
  assert.notDeepEqual(f.events[0].screenshot, f.events[1].screenshot)
})

test('no beforeEach: keep a required dialog or a ready screen on desktop and Android', async () => {
  for (const android of [true, false]) {
    for (const choice of [ready, { decision: 'keep', reason: '查询弹窗就是目标' }]) {
      const f = simulate([choice], { android })
      assert.ok((await f.run()).passed)
      assert.deepEqual(f.log, ['检查页面', '查询', '显示结果'])
    }
  }
})

test('collapse and navigate are independently located and verified, including on Android', async () => {
  const f = simulate([{ ...dismiss, decision: 'collapse', target: '城市' }, gate,
    { ...dismiss, decision: 'navigate', target: '客户管理', verified: true }, gate, ready], { android: true })
  const result = await f.run()
  assert.ok(result.passed, result.actual)
  assert.equal(f.log.filter(s => s === '恢复点击').length, 2)
  assert.equal(f.log.filter(s => s === '检查页面').length, 3)
})

test('dirty, uncertain, forbidden and preserved screens stop before formal steps or automatic restarts', async () => {
  for (const [replies, preserve] of [
    [[{ decision: 'blocked', reason: '有未保存的输入' }]], [[undefined]], [[{ ...dismiss, clean: false }]],
    [[{ ...dismiss, target: '保存' }]], [[{ ...dismiss, decision: 'navigate', target: '删除' }]],
    [[dismiss], true], [[dismiss, { ...gate, needed: false }]], [[dismiss, { ...gate, clean: false }]],
  ]) {
    const f = simulate(replies, { preserve })
    const result = await f.run(sample(), { allowed: () => true, restart: () => assert.fail('unexpected restart') })
    assert.equal(result.outcome, 'blocked')
    assert.equal(result.unsettled, true)
    assert.equal(f.events.at(-1).outcome, 'blocked')
    assert.ok(!f.log.includes('恢复点击') && !f.log.includes('查询'))
  }
})

test('do not repeat an unverified tap, repeat a proposal or exceed the limit', async () => {
  for (const next of [{ ...ready, verified: false }, { ...dismiss, verified: true },
    { ...dismiss, verified: true, decision: 'navigate', target: '主界面' }]) {
    const f = simulate([dismiss, gate, next])
    const result = await f.run(sample({ recovery: { ...limits, max_actions: next.target === '主界面' ? 1 : 3 } }))
    assert.equal(result.outcome, 'blocked')
    assert.equal(f.log.filter(s => s === '恢复点击').length, 1)
    assert.ok(!f.log.includes('查询'))
  }
})

test('manual stop and timeout do not dispatch a pending action', async () => {
  const f = simulate([dismiss, gate], { waitForControl: () => f.controller.abort() })
  await assert.rejects(f.run(), { name: 'AbortError' })
  assert.ok(!f.log.includes('恢复点击'))
  const slow = simulate([({ abortSignal }) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => resolve(ready), 1800)
    abortSignal.addEventListener('abort', () => { clearTimeout(timer); reject(abortSignal.reason) })
  })])
  const result = await slow.run(sample({ recovery: { ...limits, timeout_seconds: 1 } }))
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /时限/)
  assert.ok(!slow.log.includes('查询'))
})

test('after a restart, inspect the new device and stop the retry on an unsafe screen', async () => {
  const first = simulate([ready], { pass: false })
  const next = simulate([{ decision: 'blocked', reason: '操作需要确认' }])
  const result = await first.run(sample(), { allowed: () => true,
    restart: async () => ({ agent: next.agent, device: next.device, targetName: '重启窗口' }) })
  assert.equal(result.outcome, 'blocked', result.actual)
  assert.deepEqual(next.log, ['检查页面'])
})

test('two consecutive cases on one device: clear an empty overlay but pause on dirty data instead of restarting', async () => {
  for (const dirty of [false, true]) {
    const f = simulate([ready, dirty ? { decision: 'blocked', reason: '存在未保存的修改' } : dismiss, gate, ready])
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
    assert.equal(events.filter(e => e.step === '页面恢复 · 检查').length, dirty ? 1 : 2)
    assert.equal(f.log.filter(s => s === '查询').length, dirty ? 1 : 2)
    assert.equal(f.log.filter(s => s === '恢复点击').length, dirty ? 0 : 1)
    assert.equal(finish.requires_review, dirty)
    assert.equal(closed, !dirty)
  }
})

test('real ComputerAgent sees the upcoming case and Skill in the preflight query, independent of YAML', async t => {
  const requests = []
  const taps = []
  const device = new WindowDevice({}, {
    async request(command) {
      if (command.op === 'tap') taps.push(command)
      return { width: 320, height: 200, image: frames[taps.length] }
    }, close() {},
  })
  const json = data => '<observation>观察界面</observation><data-json>' + JSON.stringify(data) + '</data-json>'
  const replies = [json(dismiss), '{"bbox_2d":[450,450,550,550]}', json(gate), json(ready),
    '{"bbox_2d":[200,200,500,400]}', '<observation>可见</observation><data-json>{"result":true}</data-json>']
  const model = platformModelOptions({ name: 'offline', family: 'qwen3' }, async body => {
    requests.push(JSON.stringify(body.messages))
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...model })
  t.after(() => agent.destroy())
  const result = await executeDesktopCase(agent, '离线测试', sample(), () => {}, new AbortController().signal, { device })
  assert.ok(result.passed, result.actual)
  assert.equal(requests.length, 6)
  assert.equal(taps.length, 2)
  assert.match(requests[0], /查看客户/)
  assert.match(requests[0], /查询入口在右侧/)
  assert.doesNotMatch(requests[0], /仅正式步骤可见/)
  assert.match(requests[2], /红圈/)
  assert.match(requests[4], /仅正式步骤可见/)
})

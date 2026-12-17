import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ComputerAgent } from '@midscene/computer'
import sharp from 'sharp'
import { ElementFlow } from './element-flow.mjs'
import { executeDesktopCase } from './executors.mjs'
import { WindowDevice } from './window-device.mjs'
import { platformModelOptions } from './platform-model.mjs'

const config = { engine: 'midscene-desktop', windowsLaunch: { path: 'D:\\test.exe' } }
const signal = new AbortController().signal
const data = (step, name = '张三') => ({
  actions: [step], skills: [{ id: 1, number: 2, body: '示例' }], policy: { verification: 'final' },
  module: '工件库', test_data: JSON.stringify({ name }), expected: '菜单已展开', preconditions: '已启动',
})
async function frame(offset = 0, width = 400) {
  const pixels = await sharp({ create: { width, height: 300, channels: 3, background: 'white' } })
    .composite([{ input: { create: { width: 85, height: 34, channels: 3, background: '#215d87' } },
      left: 40 + offset, top: 25 }]).jpeg().toBuffer()
  return 'data:image/jpeg;base64,' + pixels.toString('base64')
}
const before = await frame(), after = await frame(170)
const nav = '点击“工件库管理”'
const action = (image, value, x = 80) => ({
  type: 'Action Space', subType: value ? 'Input' : 'Tap', status: 'finished',
  param: { locate: { center: [x, 45] }, value },
  uiContext: { screenshot: { base64: image }, shotSize: { width: 400, height: 300 } },
})

function deviceStub(image = before) {
  return {
    image, calls: [],
    async screenshotBase64() { return this.image },
    actionSpace() {
      return ['Tap', 'Input'].map(name => ({ name, call: async param => {
        this.calls.push(param)
        this.image = after
      } }))
    },
  }
}
const agentStub = () => ({ dump: { executions: [] }, logs: [], async recordToReport(title) { this.logs.push(title) } })
async function learn(item, observed, final = after) {
  const flow = new ElementFlow(item, config)
  const agent = agentStub()
  await flow.run(0, item.actions[0], deviceStub(final), agent, signal, async () => {
    agent.dump.executions.push({ tasks: observed })
    return 'done'
  })
  return flow.results.map((entry, i) => ({ ...entry, enabled: true, id: i + 1 }))
}

test('real SDK action learns a verified target, next execution uses window-local tap and keeps evidence', async () => {
  const item = data(nav)
  let image = before, plans = 0, taps = 0, assertions = 0, checks = 0
  const device = new WindowDevice({}, {
    async request(command) {
      if (command.op === 'tap') { taps++; image = after }
      return { width: 400, height: 300, image: image.split(',')[1] }
    },
    close() {},
  })
  const replies = [
    '<planning>click</planning><log>click</log><action-type>Tap</action-type>' +
      '<action-param-json>{"locate":{"prompt":"button","bbox_2d":[100,100,300,200]}}</action-param-json>',
    '<planning>done</planning><complete success="true">ok</complete>',
  ]
  const options = platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 10 }, async () => {
    plans++
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    const flow = new ElementFlow(item, config)
    await flow.run(0, nav, device, agent, signal, text => agent.aiAct(text, { cacheable: false }))
    assert.equal(flow.results.length, 1)
    assert.equal(flow.results[0].source, 'learn')
    image = before
    const second = new ElementFlow(item, config)
    second.load([{ ...flow.results[0], enabled: true, id: 1 }])
    const events = []
    agent.createInsight = () => ({ aiQuery: async () => {
      assertions++
      return { checks: [{ id: 1, status: 'pass', actual: '菜单已展开', frames: [1] }] }
    } })
    const result = await executeDesktopCase(agent, 'demo', item, row => events.push(row), signal, {
      flow: second, device, checkWindow: async () => { checks++; await device.checkWindow() },
      capture: () => device.evidence(),
    })
    assert.equal(result.passed, true)
    assert.equal(plans, 2)
    assert.equal(taps, 2)
    assert.equal(checks, 1)
    assert.equal(assertions, 1)
    assert.match(events[0].actual, /复用元素/)
    assert.ok(events[0].screenshot.length > 0)
    assert.ok(agent.dump.executions.some(e => e.name.includes('复用元素')))
    assert.equal(events[0].element_step, 1)
    assert.equal(events[0].elements[0].source, 'reuse')
    assert.deepEqual(second.stepFeedback(1), {})
    assert.deepEqual(second.finalFeedback(true), {})
  } finally { await agent.destroy() }
})

test('a verified action is reported before the next action and survives an uncertain final check', async () => {
  const item = data(nav)
  item.actions.push('核对记录')
  const flow = new ElementFlow(item, config)
  flow.load([], 'step')
  const events = [], agent = agentStub()
  agent.setAIContext = () => {}
  agent.aiAct = async prompt => {
    if (prompt.endsWith(nav)) agent.dump.executions.push({ tasks: [action(before)] })
    else assert.equal(events[0].elements[0].source, 'learn')
    return 'ok'
  }
  agent.createInsight = () => ({ aiQuery: async () => ({
    checks: [{ id: 1, status: 'uncertain', frames: [], actual: '缺少记录凭证' }],
  }) })
  const result = await executeDesktopCase(agent, 'demo', item, row => events.push(row), signal, {
    flow, device: deviceStub(after), checkWindow: async () => {},
    capture: async () => Buffer.from(after.split(',')[1], 'base64'),
  })
  assert.equal(result.outcome, 'uncertain')
  assert.equal(events[0].element_step, 1)
  assert.equal(events[0].elements[0].name, '工件库管理')
  assert.ok(events[0].elements[0].locator.patch)
  assert.equal(events[1].elements, undefined)
  assert.deepEqual(flow.finalFeedback(false), {})
})

test('a per-step assertion must pass before a locator is learned', async () => {
  for (const status of ['pass', 'fail', 'uncertain']) {
    const item = data(nav)
    item.policy.verification = 'step'
    item.assertions = [item.expected]
    const flow = new ElementFlow(item, config)
    flow.load([], 'step')
    const events = [], agent = agentStub()
    agent.setAIContext = () => {}
    agent.aiAct = async () => {
      agent.dump.executions.push({ tasks: [action(before)] })
      return 'ok'
    }
    agent.createInsight = () => ({ aiQuery: async () => ({
      checks: [{ id: 1, status, frames: [1], actual: '检查菜单状态' }],
    }) })
    const result = await executeDesktopCase(agent, 'demo', item, row => events.push(row), signal, {
      flow, device: deviceStub(after), checkWindow: async () => {},
      capture: async () => Buffer.from(after.split(',')[1], 'base64'),
    })
    assert.equal(result.passed, status === 'pass')
    assert.equal(events[0].elements?.[0]?.source, status === 'pass' ? 'learn' : undefined)
    assert.deepEqual(flow.stepFeedback(2), {})
    assert.deepEqual(flow.finalFeedback(result.passed), {})
  }
})

test('older servers receive only the legacy batch on successful completion', async () => {
  const flow = new ElementFlow(data(nav), config)
  flow.load([], 'case')
  const agent = agentStub()
  await flow.run(0, nav, deviceStub(after), agent, signal, async () => {
    agent.dump.executions.push({ tasks: [action(before)] })
  })
  assert.deepEqual(flow.stepFeedback(1), {})
  assert.deepEqual(flow.finalFeedback(false), {})
  assert.equal(flow.finalFeedback(true).elements[0].source, 'learn')
})

test('input reuses the locator with current test data, never the recorded value', async () => {
  const step = '在“操作员”输入“' + '$' + '{name}”'
  const entries = await learn(data(step), [action(before, '张三')])
  assert.equal(entries.length, 1)
  assert.doesNotMatch(JSON.stringify(entries), /张三/)
  const flow = new ElementFlow(data(step, '李四'), config)
  flow.load(entries)
  const device = deviceStub()
  await flow.run(0, step, device, agentStub(), signal, assert.fail)
  assert.equal(device.calls[0].value, '李四')
  assert.equal((await learn(data(step), [action(before, '其他人')])).length, 0)
})

test('a replayable sequence can resume in AI at the first unmatched action only', async () => {
  const step = '展开当前工件库右侧的“工件库管理”菜单，点击“新增工件库”'
  const entries = await learn(data(step), [action(before), action(after, undefined, 240)], before)
  assert.equal(entries.length, 2)
  const flow = new ElementFlow(data(step), config)
  flow.load([entries[0]])
  const device = deviceStub(), tail = []
  await flow.run(0, step, device, agentStub(), signal, text => tail.push(text))
  assert.equal(device.calls.length, 1)
  assert.deepEqual(tail, ['点击“新增工件库”'])
})

test('size, local image, disabled locator or different skill force fresh planning before any action', async () => {
  const entries = await learn(data(nav), [action(before)])
  for (const [image, enabled] of [[await frame(0, 450), true], [await frame(2), true], [before, false]]) {
    const flow = new ElementFlow(data(nav), config)
    flow.load([{ ...entries[0], enabled }])
    const device = deviceStub(image), calls = []
    await flow.run(0, nav, device, agentStub(), signal, text => calls.push(text))
    assert.deepEqual(calls, [nav])
    assert.equal(device.calls.length, 0)
    assert.equal(flow.results[0]?.source, enabled ? 'miss' : undefined)
  }
  const changed = data(nav)
  changed.skills[0].number++
  assert.notEqual(new ElementFlow(changed, config).keys[0], entries[0].key)
})

test('never repeats a dispatched action after an error or cancellation', async () => {
  const flow = new ElementFlow(data(nav), config)
  flow.load(await learn(data(nav), [action(before)]))
  const device = deviceStub()
  let dispatches = 0
  device.actionSpace = () => [{ name: 'Tap', call: async () => { dispatches++; throw new Error('窗体失效') } }]
  await assert.rejects(flow.run(0, nav, device, agentStub(), signal, assert.fail), /窗体失效/)
  await assert.rejects(flow.run(0, nav, device, agentStub(), AbortSignal.abort(), assert.fail), /abort/i)
  assert.equal(dispatches, 1)
})

test('submission, devices, mixed assertions and ambiguous actions stay with Midscene', async () => {
  for (const step of ['点击“确认”', '点击“删除列表”', '点击“连接传感器”', '在“密码”输入“abc”',
    '点击“工件库管理”，检查菜单', '在“备注”输入多个随机值', '展开“设置”菜单，点击“保存”']) {
    assert.equal(new ElementFlow(data(step), config).keys.length, 0)
  }
  assert.equal((await learn(data(nav), [action(before), action(after)])).length, 0)
})

test('only the mismatched control in a compound action is invalidated, with no second click or AI retry', async () => {
  const item = data('展开“工件库管理”菜单，点击“新增工件库”')
  const flow = new ElementFlow(item, config)
  flow.load(await learn(item, [action(before), action(after, undefined, 240)], before))
  const device = deviceStub(), agent = agentStub(), events = []
  agent.setAIContext = () => {}
  agent.aiAct = assert.fail
  await assert.rejects(executeDesktopCase(agent, 'demo', item, row => events.push(row), signal, {
    device, flow, checkWindow: async () => {},
  }), /避免重复操作/)
  assert.equal(device.calls.length, 2)
  assert.equal(events[0].outcome, 'error')
  assert.equal(events[0].element_step, 1)
  assert.deepEqual(events[0].elements.map(row => [row.source, row.name]), [['invalid', '新增工件库']])
  assert.deepEqual(flow.finalFeedback(false), {})
})

test('app or Android serial changes isolate targets and foreground checks still block replay', async () => {
  const target = { serial: 'emulator-5554', package: 'com.example.test' }
  const android = target => new ElementFlow(data(nav), { engine: 'midscene-android', target })
  const flow = android(target)
  assert.notEqual(flow.keys[0], android({ ...target, serial: 'emulator-5556' }).keys[0])
  assert.notEqual(flow.keys[0], android({ ...target, package: 'com.example.other' }).keys[0])
  const [entry] = await learn(data(nav), [action(before)])
  flow.load([{ ...entry, key: flow.keys[0] }])
  const device = deviceStub(), agent = agentStub()
  agent.setAIContext = () => {}
  await assert.rejects(executeDesktopCase(agent, target.package, data(nav), assert.fail, signal, {
    device, flow, checkAndroidApp: async () => { throw new Error('前台应用已改变') },
  }), /前台应用已改变/)
  assert.deepEqual(device.calls, [])
})

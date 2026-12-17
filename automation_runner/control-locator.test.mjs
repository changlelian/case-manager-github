import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { ComputerAgent } from '@midscene/computer'
import { WindowDevice } from './window-device.mjs'
import { ElementFlow, ElementMismatch } from './element-flow.mjs'
import { executeDesktopCase } from './executors.mjs'
import { platformModelOptions } from './platform-model.mjs'
import { resolveControl } from './control-locator.mjs'
import sharp from 'sharp'

const digest = text => createHash('sha256').update(text).digest('hex')
const signal = new AbortController().signal
const row = (name, index, role = 'Button') => ({
  label: digest(name), role, parent: digest('drawer'), enabled: true, index,
  generation: 1, x: 40 + index * 90, y: 28, w: 80, h: 32,
})
const menu = row('工件库管理 v', 0), add = row('新增工件库', 1)
const library = row('请输入工件库名称', 2, 'Edit'), operator = row('请输入操作员', 3, 'Edit')
const confirm = row('确定', 0)
const form = [library, operator, confirm]
const start = '点击右侧“工件库管理”，选择“新增工件库”，填入库名和操作员。'
const nav = '点击“工件库管理”'
const config = { engine: 'midscene-desktop', targetName: 'test' }
const agent = () => ({ dump: { executions: [] }, recordToReport: async () => {} })
const data = name => '工件库名称　夹具01\n操作员　' + name
function flow(step, entries = [], values = data('王工')) {
  const result = new ElementFlow({ actions: [step], test_data: values, skills: [], module: '工件库' }, config)
  result.load(entries, 'step', 'actions')
  return result
}
function fixture() {
  const bridge = {
    calls: [], rows: [menu], value: '', offset: 0,
    async request(req) {
      this.calls.push(req)
      switch (req.op) {
        case 'controls': return this.rows.map(r => ({ ...r, x: r.x + this.offset }))
        case 'tap':
        case 'controlTap':
          this.rows = this.rows.length === 1 ? [menu, add] : form
          return true
        case 'text':
        case 'controlInput':
          this.value = req.text
          return true
        case 'controlValue': return this.value === req.text
        case 'capture': return { image: this.image, width: 400, height: 300 }
        default: assert.fail('unexpected request ' + req.op)
      }
    },
    close() {},
  }
  const device = new WindowDevice(config, bridge)
  device.dimensions = { width: 400, height: 300 }
  return { bridge, device }
}
async function perform(device, ai, sequence) {
  const actions = Object.fromEntries(device.actionSpace().map(a => [a.name, a.call]))
  const tasks = []
  for (const [type, target, value] of sequence) {
    const param = { locate: { center: [target.x + 40, target.y + 16] }, value }
    await actions[type](param)
    tasks.push({ type: 'Action Space', subType: type, status: 'finished', param })
  }
  ai.dump.executions.push({ tasks })
}
const asEntries = rows => rows.map((row, i) => ({ ...row, id: i + 1, enabled: true }))

test('one worksheet step teaches four separate actions and replays moved controls without screenshots or old values', async () => {
  const first = flow(start)
  assert.equal(first.keys.length, 4)
  const { bridge, device } = fixture()
  const ai = agent()
  await first.run(0, start, device, ai, signal, () => perform(device, ai, [
    ['Tap', menu], ['Tap', add], ['Input', library, '夹具01'], ['Input', operator, '王工'],
  ]))
  const entries = asEntries(first.stepFeedback(1).elements)
  assert.deepEqual(entries.map(e => e.locator.position), [1, 2, 3, 4])
  assert.deepEqual(entries.map(e => e.locator.control.label), [menu, add, library, operator].map(r => r.label))
  assert.deepEqual(entries.slice(0, 2).map(e => e.locator.state.label), [add.label, library.label])
  assert.doesNotMatch(JSON.stringify(entries), /夹具01|王工|generation|width|center/)
  const second = flow(start, entries, data('赵工'))
  bridge.rows = [menu]
  bridge.calls = []
  bridge.offset = 20
  const message = await second.run(0, start, device, ai, signal, assert.fail)
  assert.match(message, /控件属性/)
  assert.equal(bridge.calls.some(c => c.op === 'capture'), false)
  assert.deepEqual(bridge.calls.filter(c => c.op === 'controlTap' || c.op === 'controlInput').map(c => c.index), [0, 1, 2, 3])
  assert.equal(bridge.value, '赵工')
  assert.deepEqual(second.stepFeedback(1).elements.map(e => e.source), Array(4).fill('reuse'))
})

test('real Midscene task supplies a pre-click UIA target and stores its image fallback', async () => {
  const { bridge, device } = fixture()
  const image = async x => (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .composite([{ input: { create: { width: 70, height: 30, channels: 3, background: 'blue' } },
      left: x, top: 25 }]).jpeg().toBuffer()).toString('base64')
  const initial = await image(45)
  bridge.image = initial
  const replies = [
    '<planning>click</planning><log>click</log><action-type>Tap</action-type>' +
      '<action-param-json>{"locate":{"prompt":"menu","bbox_2d":[100,100,300,200]}}</action-param-json>',
    '<planning>done</planning><complete success="true">ok</complete>',
  ]
  const options = platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 10 }, async () => {
    if (replies.length === 1) bridge.image = await image(140)
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const ai = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    const first = flow(nav)
    await first.run(0, nav, device, ai, signal, text => ai.aiAct(text, { cacheable: false }))
    const [item] = first.stepFeedback(1).elements
    assert.equal(item.locator.control.label, menu.label)
    assert.equal(item.locator.state.label, add.label)
    assert.ok(item.locator.patch)
    assert.equal(device.observeAction, undefined)
    // Existing image-only records can acquire a UIA selector on successful replay.
    const { control, state, ...legacy } = item.locator
    const current = bridge.image
    const request = bridge.request.bind(bridge)
    bridge.request = async command => {
      const result = await request(command)
      if (command.op === 'tap') bridge.image = current
      return result
    }
    bridge.image = initial
    bridge.rows = [menu]
    const upgrade = flow(nav, asEntries([{ ...item, locator: legacy }]))
    await upgrade.run(0, nav, device, ai, signal, assert.fail)
    const [upgraded] = upgrade.stepFeedback(1).elements
    assert.equal(upgraded.source, 'reuse')
    assert.deepEqual(upgraded.locator.control, control)
    assert.deepEqual(upgraded.locator.state, state)
    bridge.image = initial
    bridge.rows = []
    const imageFallback = flow(nav, asEntries([item]))
    const method = await imageFallback.run(0, nav, device, ai, signal, assert.fail)
    assert.match(method, /图像/)
    assert.equal(imageFallback.stepFeedback(1).elements[0].source, 'reuse')
  } finally { await ai.destroy() }
})

test('unparsed, extra, sensitive and non-click actions are learned independently without becoming replay commands', async () => {
  const step = '按界面提示完成操作，点击“确定”'
  const inventory = flow(step)
  const ai = agent(), { bridge, device } = fixture()
  bridge.rows = form
  assert.deepEqual(inventory.keys, [])
  await inventory.run(0, step, device, ai, signal, async () => {
    await perform(device, ai, [['Input', operator, 'private text'], ['Tap', confirm]])
    ai.dump.executions.push({ tasks: ['DoubleClick', 'KeyboardPress', 'Scroll', 'Hover', 'RightClick', 'ClearInput', 'Swipe']
      .map(subType => ({ type: 'Action Space', subType, status: 'finished', param: { value: 'private text' } })) })
  })
  const rows = inventory.stepFeedback(1).elements
  assert.equal(rows.length, 9)
  assert.ok(rows.every((row, i) => row.source === 'observe' && row.locator.observe && row.locator.position === i + 1))
  assert.doesNotMatch(JSON.stringify(rows), /private text/)
  assert.equal(new Set(rows.map(r => r.key)).size, 9)
  assert.deepEqual(rows.map(r => r.kind), ['input', 'tap', 'double', 'key', 'scroll', 'hover', 'right', 'clear', 'swipe'])
  const failed = flow(step)
  await failed.run(0, step, device, agent(), signal, () => {})
  assert.deepEqual(failed.stepFeedback(1, false), {})
})

test('an unparsed action can learn a real control but stays observation-only and needs successful step evidence', async () => {
  for (const pass of [true, false]) {
    const step = '点击“确定”'
    const f = flow(step), { device, bridge } = fixture(), ai = agent()
    bridge.rows = form
    await f.run(0, step, device, ai, signal, () => perform(device, ai, [['Tap', confirm]]))
    const saved = f.stepFeedback(1, pass)
    if (!pass) assert.deepEqual(saved, {})
    else {
      assert.equal(saved.elements[0].locator.control.label, confirm.label)
      assert.equal(saved.elements[0].name, '确定')
      assert.equal(saved.elements[0].source, 'observe')
    }
  }
})

test('ambiguous, disabled, changed-parent and stale controls do not authorize clicks', async () => {
  const { label, role, parent } = menu
  const selector = { label, role, parent }
  assert.equal(resolveControl([menu, { ...menu, parent: digest('another') }], selector), menu)
  for (const rows of [[menu, menu], [{ ...menu, enabled: false }], [{ ...menu, parent: digest('other') }], []]) {
    const { device, bridge } = fixture()
    bridge.rows = rows
    const f = flow(nav)
    f.load([{ key: f.keys[0], id: 1, enabled: true, locator: { control: selector, state: { label: add.label, role } } }], 'step', 'actions')
    const prompts = []
    await f.run(0, nav, device, agent(), signal, text => prompts.push(text))
    assert.deepEqual(prompts, [nav])
    assert.deepEqual(bridge.calls.map(c => c.op), ['controls'])
  }
})

test('a property transition that takes longer than two seconds is polled without replaying the tap', async () => {
  const f = flow(nav)
  f.load([{ key: f.keys[0], id: 1, enabled: true, locator: { control: menu, state: add } }], 'step', 'actions')
  const { device, bridge } = fixture()
  const start = performance.now()
  device.controls = async () => performance.now() - start < 2150 ? [menu] : [menu, add]
  assert.match(await f.run(0, nav, device, agent(), signal, assert.fail), /复用元素/)
  assert.equal(bridge.calls.filter(c => c.op === 'controlTap').length, 1)
})

test('failure after a property click invalidates only that entry and never retries with image or AI', async () => {
  const f = flow(nav)
  f.load([{ key: f.keys[0], id: 1, enabled: true, locator: { patch: 'backup', control: menu,
    state: { role: 'Edit', label: operator.label } } }], 'step', 'actions')
  const { device, bridge } = fixture()
  await assert.rejects(f.run(0, nav, device, agent(), signal, assert.fail), ElementMismatch)
  assert.equal(bridge.calls.filter(c => c.op === 'controlTap').length, 1)
  assert.equal(bridge.calls.some(c => c.op === 'capture'), false)
  assert.equal(f.stepFeedback(1, false).elements[0].source, 'invalid')
})

test('worksheet instructions retain the current literals and leave nonliteral or ambiguous data to the agent', () => {
  const step = '按测试数据依次填写“工件库名称”“操作员”“备注信息”。'
  const f = flow(step, [], data('Li Ming') + '\n备注信息　一号工位')
  assert.deepEqual(f.plans[0].actions.map(a => a.value), ['夹具01', 'Li Ming', '一号工位'])
  for (const v of ['留空', '1 个半角空格', '王工\n操作员　赵工', ' ']) {
    assert.deepEqual(flow(step, [], data(v) + '\n备注信息　测试').keys, [])
  }
  assert.equal(flow('在“备注信息”里输入“左侧支架先点焊”。').keys.length, 1)
  assert.equal(flow('点击“工件库管理”，点击“删除”').keys.length, 0)
})

test('repeated controls keep separate action numbers even beyond the former four-action cap', () => {
  const step = Array.from({ length: 6 }, (_, i) => '在“操作员”里输入“张' + i + '”').join('，')
  const f = flow(step)
  assert.equal(f.keys.length, 6)
  assert.equal(f.plans[0].actions.length, 6)
  assert.deepEqual(flow(step.replaceAll('张', '李')).keys, f.keys)
})

test('a control-only step samples locally but sends just one settled screenshot for the business assertion', async () => {
  const { device, bridge } = fixture(), ai = agent()
  const f = flow(nav)
  f.load([{ key: f.keys[0], id: 2, enabled: true, locator: { control: menu, state: add } }], 'step', 'actions')
  let evidence = 0, assertions = 0, reports = 0
  ai.setAIContext = () => {}
  ai.aiAct = assert.fail
  ai.recordToReport = async (name, { screenshotBase64 }) => {
    assert.match(name, /控件属性/)
    assert.match(screenshotBase64, /^data:image\/jpeg;base64,/)
    reports++
  }
  ai.createInsight = () => ({ aiQuery: async () => {
    assertions++
    return { checks: [{ id: 1, status: 'pass', frames: [1], actual: '菜单展开' }] }
  } })
  const events = []
  const image = await sharp({ create: { width: 100, height: 100, channels: 3, background: 'blue' } }).jpeg().toBuffer()
  const initial = await sharp(image).negate().jpeg().toBuffer()
  const result = await executeDesktopCase(ai, 'demo', {
    actions: [nav], module: '工件库', expected: '菜单展开', preconditions: '', test_data: '', skills: [],
  }, event => events.push(event), signal, {
    flow: f, device, checkWindow: async () => {}, capture: async () => { evidence++; return bridge.rows.length === 1 ? initial : image },
  })
  assert.equal(result.passed, true)
  assert.equal(evidence, 4)
  assert.deepEqual([assertions, reports], [1, 1])
  assert.deepEqual(bridge.calls.map(c => c.op), ['controls', 'controlTap', 'controls'])
  assert.equal(events[0].elements[0].source, 'reuse')
})

test('a delayed dialog after a compound control replay replaces stale menu frames without another click', async () => {
  const step = '1、点击右侧“工件库管理”，选择“新增工件库”。'
  const expected = '1、“新建工件库”窗口打开，名称、操作员和备注均为空。'
  const { device, bridge } = fixture()
  const f = flow(step)
  f.load([menu, add].map((control, i) => ({ key: f.keys[i], id: i + 1, enabled: true,
    locator: { control, state: i ? library : add } })), 'step', 'actions')
  const image = color => sharp({ create: { width: 320, height: 180, channels: 3, background: color } }).jpeg().toBuffer()
  const home = await image('white'), dialog = await image('navy')
  const popup = await sharp(home).composite([{ input: { create: { width: 36, height: 25, channels: 3,
    background: 'black' } }, left: 280, top: 30 }]).jpeg().toBuffer()
  const loading = await image('gray')
  const frames = [popup, popup, popup, loading, dialog, dialog, dialog]
  const events = [], verified = [], reports = []
  const ai = { ...agent(), setAIContext() {}, aiAct: assert.fail,
    recordToReport: async (_, data) => reports.push(data.screenshotBase64),
    createInsight: get => ({ aiQuery: async () => {
      verified.push(get().screenshot.base64)
      return { checks: [{ id: 1, status: 'pass', frames: [1], actual: '窗口打开' }] }
    } }),
  }
  const result = await executeDesktopCase(ai, 'demo', {
    actions: [step], assertions: [expected], policy: { verification: 'step' }, skills: [], expected,
  }, e => events.push(e), signal, {
    flow: f, device, checkWindow: async () => {},
    capture: async () => {
      if (bridge.rows.length === 1) return home
      bridge.rows = [...form, row('备注信息', 4, 'Edit'), row('取消', 5)]
      return frames.shift() ?? dialog
    },
  })
  assert.equal(result.passed, true)
  assert.equal(bridge.calls.filter(c => c.op === 'controlTap').length, 2)
  assert.equal(events[0].screenshot, dialog)
  assert.equal(frames.length, 0)
  assert.equal(verified.length, 1)
  assert.ok(verified[0].endsWith(dialog.toString('base64')))
  assert.deepEqual(reports, ['data:image/jpeg;base64,' + dialog.toString('base64')])
})

test('cancellation during a live search never commits the resolved control', async () => {
  const f = flow(nav), controller = new AbortController()
  f.load([{ key: f.keys[0], id: 2, enabled: true, locator: { control: menu, state: add } }], 'step', 'actions')
  const { device } = fixture()
  device.controls = async () => { controller.abort(); return [menu] }
  device.activateControl = assert.fail
  await assert.rejects(f.run(0, nav, device, agent(), controller.signal, assert.fail), /abort/i)
  assert.deepEqual(f.results, [])
})

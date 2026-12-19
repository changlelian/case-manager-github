import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { gunzipSync } from 'node:zlib'
import test from 'node:test'
import { ComputerAgent } from '@midscene/computer'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { nativeFormat, readNativeCase } from './midscene-test.mjs'
import { platformModelOptions } from './platform-model.mjs'
import { caseReporter } from './report.mjs'
import { taskCases } from './skill-context.mjs'
import { WindowDevice } from './window-device.mjs'

function fixture() {
  const item = {
    id: 1, title: '连续空格', module: '编辑', test_data: '备注　A  工位',
    preconditions: '列表没有同名记录', actions: ['在备注中输入', '点击“取消”'],
    assertions: ['保留两个空格', '窗口关闭'], expected: '保留两个空格\n窗口关闭',
    policy: { verification: 'step', preparation: { max_actions: 2, timeout_seconds: 15 },
      forbidden_actions: ['禁止删除记录'] },
    yaml_format: nativeFormat, yaml_step_sizes: [5, 2],
    midscene_yaml: [
      'beforeEach:', '  - aiAct: 展示列表', '  - aiAssert: 列表没有同名记录',
      'cases:', '  - name: "#1 · 连续空格"', '    steps:',
      '      - aiInput: { prompt: 备注, value: A }',
      '      - aiKeyboardPress: Space', '      - aiKeyboardPress: Space',
      '      - aiInput: { prompt: 备注, value: 工位, options: { mode: typeOnly } }',
      '      - aiAssert: 保留两个空格', '      - aiTap: 取消', '      - aiAssert: 窗口关闭',
    ].join('\n'),
  }
  return taskCases({
    skill_catalog: [
      { id: 4, number: 1, kind: 'overview', body: '概览注入验证' },
      { id: 5, number: 2, kind: 'module', module: '编辑', body: '编辑模块注入验证' },
      { id: 6, number: 2, kind: 'module', module: '其它', body: '不相关模块' },
    ],
    cases: [{ ...sign(item), skill_refs: [0, 1] }],
  })[0]
}

function sign(item) {
  return { ...item, yaml_sha256: createHash('sha256').update(item.midscene_yaml).digest('hex') }
}

function simulate(item, agent = {}, opts = {}) {
  const events = []
  const contexts = []
  const controller = new AbortController()
  const device = {}
  const mock = {
    setAIContext(key, value) { assert.equal(key, 'default'); contexts.push(value) },
    async aiAssert() { return { pass: true } },
    async aiTap() {}, async aiInput() {}, async aiAct() {}, async aiKeyboardPress() {},
    ...agent,
  }
  return {
    events, contexts, controller, device, mock,
    run: (row = item) => executeDesktopCase(mock, '离线窗口', row, event => events.push(event),
      controller.signal, { device, ...opts }),
  }
}

test('Midscene Test uses beforeEach, actual ComputerAgent and an entirely offline bridge and model', async () => {
  const commands = []
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  const device = new WindowDevice({}, {
    async request(command) { commands.push(command); return { width: 400, height: 300, image } },
    close() {},
  })
  const ok = '<observation>正常</observation><data-json>{"result":true}</data-json>'
  const locate = '{"bbox_2d":[20,200,100,460]}'
  const replies = [
    '<planning>open</planning><log>open</log><action-type>Tap</action-type>' +
      '<action-param-json>{"locate":{"prompt":"显示列表","bbox_2d":[100,100,300,200]}}</action-param-json>',
    '<planning>done</planning><complete success="true">ok</complete>', ok, locate, locate, ok, locate, ok,
  ]
  const requests = []
  const options = platformModelOptions({ name: 'offline', family: 'qwen3', timeout_seconds: 10 }, async body => {
    requests.push(JSON.stringify(body))
    assert.ok(replies.length)
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  const events = []
  try {
    const item = fixture()
    Object.assign(item.policy.preparation, { mode: 'goal', list_mode: 'select' })
    item.skills.unshift({ id: 7, number: 1, kind: 'platform', body: '平台规则注入验证' })
    const result = await executeDesktopCase(agent, '离线窗口', item, e => events.push(e),
      new AbortController().signal, { device })
    assert.ok(result.passed, result.actual)
    assert.equal(events.length, 9)
    assert.equal(replies.length, 0)
    assert.ok(requests.every(q => ['平台规则注入验证', '概览注入验证', '编辑模块注入验证', '禁止删除记录', 'A  工位']
      .every(s => q.includes(s))))
    assert.ok(requests.every(q => !q.includes('不相关模块')))
    assert.match(requests[0], /达成该条件所需的应用内操作/)
    assert.doesNotMatch(requests[0], /前置准备不得连接或操作设备|不得提前执行正式步骤、提交/)
    assert.doesNotMatch(requests.at(-1), /达成该条件所需的应用内操作/)
    assert.deepEqual(commands.filter(c => ['text', 'key'].includes(c.op)), [
      { op: 'text', text: 'A', replace: true }, { op: 'key', key: 32 }, { op: 'key', key: 32 },
      { op: 'text', text: '工位', replace: false },
    ])
    assert.equal(device.beforeDispatch, undefined)
    const report = await caseReporter(agent)()
    assert.ok(JSON.parse(gunzipSync(report)).executions.length)
  } finally { await agent.destroy() }
})

test('real Midscene Test retry runs beforeEach and every approved step with fresh ComputerAgent and guards', { timeout: 30000 }, async t => {
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  const runs = []
  function session(pass) {
    const commands = []
    runs.push(commands)
    const device = new WindowDevice({}, {
      async request(command) { commands.push(command.op); return { width: 400, height: 300, image } },
      close() {},
    })
    const options = platformModelOptions({ name: 'offline', family: 'qwen3' }, async body => {
      assert.match(JSON.stringify(body), /概览注入验证/)
      const content = commands.includes('tap')
        ? '<observation>检查</observation><data-json>{"result":' + pass + '}</data-json>'
        : commands.includes('pre') ? '{"bbox_2d":[20,200,100,460]}'
          : '<observation>就绪</observation><data-json>{"result":true}</data-json>'
      commands.push('pre')
      return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content } }] }
    })
    const agent = new ComputerAgent(device, { generateReport: false, ...options })
    t.after(() => agent.destroy())
    return { agent, device, targetName: '离线窗口' }
  }
  const item = sign({ ...fixture(), actions: ['点击取消'], assertions: ['窗口关闭'], expected: '窗口关闭',
    preconditions: '页面就绪', yaml_step_sizes: [2],
    midscene_yaml: 'beforeEach:\n  - aiAssert: 页面就绪\ncases:\n  - name: "#1 · 连续空格"\n    steps:\n      - aiTap: 取消\n      - aiAssert: 窗口关闭' })
  const first = session(false)
  const events = []
  const retry = { allowed: () => true, async restart(failure) {
    assert.equal(failure.outcome, 'failed')
    assert.equal(first.device.beforeDispatch, undefined)
    await first.agent.destroy()
    return session(true)
  } }
  const result = await executeDesktopCase(first.agent, first.targetName, item, e => events.push(e),
    new AbortController().signal, { device: first.device, retry })
  assert.ok(result.passed, result.actual)
  assert.deepEqual(runs.map(commands => commands.filter(op => op === 'tap').length), [1, 1])
  assert.deepEqual(events.map(e => e.outcome), ['passed', 'passed', 'failed', 'passed', 'passed', 'passed'])
})

test('precondition failure blocks all formal operations on Windows and Android', async () => {
  for (const android of [false, true]) {
    const f = simulate(fixture(), { aiAssert: async () => ({ pass: false, thought: '同名记录已存在' }) },
      android ? { checkAndroidApp() {} } : {})
    const r = await f.run()
    assert.equal(r.outcome, 'blocked')
    assert.match(r.actual, /同名记录已存在/)
    assert.equal(f.events.length, 2)
  }
})

function sensorFixture() {
  const item = fixture()
  const ip = '192.0.2.1'
  const condition = '测试传感器已连接，激光已关闭。'
  item.skills[0].rules = { reuse_sensor_ip: ip }
  item.preconditions = condition
  item.policy.preparation = { max_actions: 5, timeout_seconds: 120, sensor: { ip, condition } }
  item.midscene_yaml = item.midscene_yaml.replace('展示列表', '根据 Skill 准备目标 ' + ip + '，已满足时不操作。')
    .replace('列表没有同名记录', condition)
  return sign(item)
}

function skillFixture(ip = '') {
  const item = sensorFixture()
  item.skills[0].rules = { prepare_sensor: true, reuse_sensor_ip: ip }
  const { condition } = item.policy.preparation.sensor
  item.policy.preparation.sensor = { mode: 'skill', condition, ...(ip && { ip }) }
  item.midscene_yaml = item.midscene_yaml.replace('根据 Skill 准备目标 192.0.2.1', '按应用 Skill 检查传感器连接。' + ip)
  return sign(item)
}

test('generic preparation is scoped to published project rules on both platforms', async () => {
  for (const android of [true, false]) {
    const item = skillFixture()
    item.skills[0].rules = android ? { prepare_sensor: true } : { preparation_mode: 'skill' }
    delete item.policy.preparation.sensor
    Object.assign(item.policy.preparation, { mode: 'goal', skill_scope: {} })
    const seen = []
    const f = simulate(item, {
      async aiAct() { seen.push(f.contexts.at(-1)) },
      async aiInput() { seen.push(f.contexts.at(-1)) },
    }, android ? { checkAndroidApp() {} } : {})
    assert.ok((await f.run()).passed)
    assert.match(seen[0], /仅在应用 Skill 的授权范围内/)
    assert.doesNotMatch(seen[0], /首次连接传感器|未授权搜索/)
    assert.doesNotMatch(seen[1], /仅在应用 Skill 的授权范围内/)
    item.policy.preparation.skill_scope.ip = '192.0.2.1'
    await assert.rejects(readNativeCase(item, android), /授权或目标不一致/)
    item.skills[0].rules = {}
    await assert.rejects(readNativeCase(item, android), /授权或目标不一致/)
  }
})

test('Skill scope applies during preparation without requiring an exact sensor clause', async () => {
  const item = skillFixture('192.0.2.1')
  item.policy.preparation.mode = 'goal'
  delete item.policy.preparation.sensor.condition
  item.policy.preparation.sensor.scope = 'preconditions'
  const seen = []
  const f = simulate(item, {
    async aiAct() { seen.push(f.contexts.at(-1)) },
    async aiInput() { seen.push(f.contexts.at(-1)) },
  })
  assert.ok((await f.run()).passed)
  assert.match(seen[0], /判断是否需要首次连接传感器/)
  assert.match(seen[0], /唯一匹配 IP 192.0.2.1/)
  assert.doesNotMatch(seen[1], /判断是否需要首次连接传感器|undefined/)
  item.policy.preparation.sensor.ip = '192.0.2.2'
  await assert.rejects(readNativeCase(item, false), /应用概览授权/)
})

test('goal preparation changes the live context only for beforeEach, including Android and context reuse', async () => {
  for (const android of [false, true]) {
    const item = fixture()
    item.policy.preparation.mode = 'goal'
    item.policy.preparation.list_mode = 'select'
    const seen = []
    const f = simulate(item, {
      async aiAct() {
        seen.push(f.contexts.at(-1))
        await f.device.beforeDispatch()
      },
      async aiInput() { seen.push(f.contexts.at(-1)) },
    }, android ? { checkAndroidApp() {} } : {})
    for (const mode of ['select', 'read', 'off']) {
      item.policy.preparation.list_mode = mode
      seen.length = 0
      assert.ok((await f.run()).passed)
      assert.match(seen[0], /达成该条件所需的应用内操作/)
      assert.match(seen[0], /禁止删除记录/)
      assert.match(seen[0], /未授权搜索或首次连接传感器/)
      assert.match(seen[0], /不提前执行正式步骤/)
      assert.doesNotMatch(seen[0], /不得连接或操作设备|不得切换设备|不得提前执行正式步骤、提交|唯一已有记录/)
      assert.match(seen[0], { select: /创建缺失记录/, read: /只读查找/, off: /未开启列表/ }[mode])
      assert.doesNotMatch(seen[1], /创建缺失记录|达成该条件所需的应用内操作/)
    }
    const old = fixture()
    seen.length = 0
    assert.ok((await f.run(old)).passed)
    assert.match(seen[0], /前置准备不得连接或操作设备/)
  }
})

test('goal preparation preserves the sensor grant and resets the context on a blocked assertion', async () => {
  const item = skillFixture('192.0.2.2')
  item.policy.preparation.mode = 'goal'
  let context
  const f = simulate(item, {
    async aiAct() { context = f.contexts.at(-1) },
    async aiAssert() { return { pass: false, thought: '未满足' } },
  })
  assert.equal((await f.run()).outcome, 'blocked')
  assert.match(context, /搜索并首次连接传感器/)
  assert.doesNotMatch(context, /不得切换设备|禁止切换|不操作激光|不得连接或操作设备/)
  assert.doesNotMatch(f.contexts.at(-1), /达成该条件所需的应用内操作/)
  item.skills[0].rules = {}
  await assert.rejects(f.run(), /应用概览授权/)
})

test('Skill preparation reuses the current connection without an IP or TCP query and still asserts the original condition', async () => {
  const item = skillFixture()
  const seen = []
  const f = simulate(item, { async aiAssert(text) { seen.push(text); return { pass: true } } })
  assert.equal((await f.run()).passed, true)
  assert.equal(seen[0], item.preconditions)
  assert.match(f.contexts[0], /发现多台时停止/)
  assert.doesNotMatch(f.contexts[0], /undefined|前置准备不得连接|5055/)
  const wrong = skillFixture()
  wrong.skills[0].rules = {}
  await assert.rejects(f.run(wrong), /应用概览授权/)
  await assert.rejects(simulate(item, {}, { checkAndroidApp() {} }).run(), /Windows/)
  const other = skillFixture('192.0.2.2')
  other.skills[0].rules.reuse_sensor_ip = '192.0.2.1'
  await assert.rejects(f.run(other), /应用概览授权/)
})

test('Skill mode uses a single aiAct then the original aiAssert, including task 114 and IP reuse', async () => {
  for (const ip of ['', '192.0.2.101']) {
    const item = skillFixture(ip)
    const taps = ['左侧导航栏顶部的「搜索传感器」按钮（放大镜图标）',
      '传感器列表中唯一的设备卡片，IP 192.0.2.101，以太网 · 正常可连接',
      '已选设备区域「设备配置」下的蓝色「连接传感器」按钮']
    let connected = false
    const calls = []
    const f = simulate(item, {
      async aiQuery() { assert.fail('no second model decision before the click or after the assertion') },
      async aiAct() {
        if (connected) return
        for (const description of taps) {
          await f.device.beforeDispatch('Tap', { locate: { description } })
          calls.push(description)
        }
        connected = true
      },
      async aiAssert(text) { calls.push(text); return { pass: true } },
      async aiInput() { calls.push('input') },
    }, { readPeers: () => assert.fail('TCP checks are for legacy tasks only') })
    assert.ok((await f.run()).passed)
    assert.deepEqual(calls.slice(0, 5), [...taps, item.preconditions, 'input'])
    calls.length = 0
    assert.ok((await f.run()).passed)
    assert.deepEqual(calls.slice(0, 2), [item.preconditions, 'input'])
  }
})

test('Skill limits are delivered to Midscene and a manual stop still cancels a pending dispatch', async () => {
  const f = simulate(skillFixture('192.0.2.2'))
  assert.ok((await f.run()).passed)
  assert.match(f.contexts[0], /192\.0\.2\.2/)
  assert.match(f.contexts[0], /最多连接一次/)
  assert.match(f.contexts[0], /不得切换设备、断开、重连或操作激光/)
  const stopped = simulate(skillFixture(), { async aiAct() {
    await stopped.device.beforeDispatch('Tap', { locate: { prompt: '连接传感器' } })
    assert.fail('stop received before dispatch')
  } }, { waitForControl: async () => stopped.controller.abort() })
  await assert.rejects(stopped.run(), { name: 'AbortError' })
  assert.equal(stopped.device.beforeDispatch, undefined)
})

test('real ComputerAgent and Midscene Test connect via Skill without a TCP probe and block business steps on a failed assertion', async () => {
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  const commands = []
  const device = new WindowDevice({}, {
    async request(data) { commands.push(data.op); return { width: 400, height: 300, image } },
    close() {},
  })
  const tap = prompt => '<planning>tap</planning><log>tap</log><action-type>Tap</action-type>' +
    '<action-param-json>' + JSON.stringify({ locate: { prompt, point: [250, 250] } }) + '</action-param-json>'
  const replies = [tap('左侧导航栏的「搜索传感器」按钮'), tap('测试台'), tap('连接传感器'), '<planning>done</planning><complete success="true">ok</complete>',
    '<observation>未连接</observation><data-json>{"result":false}</data-json>']
  const queries = []
  const options = platformModelOptions({ name: 'offline', family: 'qwen4' }, async body => {
    queries.push(JSON.stringify(body.messages))
    assert.ok(replies.length)
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    const result = await executeDesktopCase(agent, '离线窗口', skillFixture(), () => {},
      new AbortController().signal, { device })
    assert.equal(result.outcome, 'blocked', result.actual)
    assert.equal(commands.filter(c => c === 'tap').length, 3)
    assert.equal(queries.length, 5)
    assert.ok(queries.every(q => !q.includes('selectedId') && !q.includes('canConnect')))
    assert.ok(queries.every(q => q.includes('概览注入验证') && q.includes('编辑模块注入验证')))
    assert.equal(replies.length, 0)
  } finally { await agent.destroy() }
})

test('Midscene may prepare the approved target, then must verify it before formal steps', async () => {
  const item = sensorFixture()
  const { ip, condition } = item.policy.preparation.sensor
  let peers = []
  const calls = []
  const f = simulate(item, {
    async aiAct() {
      calls.push('prepare')
      if (peers.length) return
      for (const prompt of ['搜索传感器', '传感器卡片 ' + ip, '连接传感器']) {
        await f.device.beforeDispatch('Tap', { locate: { prompt } })
        calls.push(prompt)
      }
      peers = [ip]
    },
    async aiAssert(prompt) {
      if (prompt === condition) calls.push('assert')
      return { pass: true }
    },
    async aiInput() { calls.push('input') },
  }, { readPeers: async () => peers })
  assert.equal((await f.run()).passed, true)
  assert.match(f.contexts[0], /192\.0\.2\.1/)
  assert.doesNotMatch(f.contexts[0], /前置检查只核验连接状态/)
  assert.match(f.contexts[0], /概览注入验证[\s\S]*编辑模块注入验证/)
  assert.deepEqual(calls.slice(0, 6), ['prepare', '搜索传感器', '传感器卡片 ' + ip, '连接传感器', 'assert', 'input'])
  calls.length = 0
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(calls.slice(0, 3), ['prepare', 'assert', 'input'])
})

test('a card marked 未连接 is a selection, not a second attempt at the connection button', async () => {
  const item = sensorFixture()
  const { ip } = item.policy.preparation.sensor
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  const commands = []
  const device = new WindowDevice({}, {
    async request(data) { commands.push(data.op); return { width: 400, height: 300, image } },
    close() {},
  })
  const tap = prompt => '<planning>tap</planning><log>tap</log><action-type>Tap</action-type>' +
    '<action-param-json>' + JSON.stringify({ locate: { prompt, point: [250, 250] } }) + '</action-param-json>'
  const replies = [tap('搜索传感器'), tap('传感器卡片 ' + ip + '（未连接）'), tap('连接传感器'),
    '<planning>done</planning><complete success="true">ok</complete>',
    '<observation>激光状态不符合要求</observation><data-json>{"result":false}</data-json>']
  const options = platformModelOptions({ name: 'offline', family: 'qwen4' }, async body => {
    const messages = JSON.stringify(body.messages)
    assert.ok(messages.includes('概览注入验证') && messages.includes('编辑模块注入验证'))
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  const events = []
  try {
    const result = await executeDesktopCase(agent, '离线窗口', item, e => events.push(e.outcome),
      new AbortController().signal, { device, readPeers: async () => [] })
    assert.equal(result.outcome, 'blocked', result.actual)
    assert.deepEqual(commands.filter(c => c === 'tap' || c === 'text'), ['tap', 'tap', 'tap'])
    assert.deepEqual(events, ['passed', 'blocked'])
    assert.equal(replies.length, 0)
  } finally { await agent.destroy() }
})

test('task 115: the real Midscene workflow can cancel a leftover dialog and reach the original assertion', async () => {
  const item = fixture()
  item.preconditions = '存在支持测试使用的工件库并选择该工件库'
  item.actions = ['打开新建 JOB 弹窗']
  item.assertions = ['弹窗打开']
  item.yaml_step_sizes = [2]
  item.midscene_yaml = [
    'beforeEach:', '  - aiAct: 根据当前画面和 Skill 准备工件库', '  - aiAssert: ' + item.preconditions,
    'cases:', '  - name: "#1 · 连续空格"', '    steps:', '      - aiTap: 新建 JOB', '      - aiAssert: 弹窗打开',
  ].join('\n')
  const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: 'white' } })
    .jpeg().toBuffer()).toString('base64')
  const commands = []
  const device = new WindowDevice({}, {
    async request(data) { commands.push(data.op); return { width: 400, height: 300, image } },
    close() {},
  })
  const prompt = '新建 JOB 对话框底部的「取消」按钮'
  const replies = [
    '<planning>关闭空白弹窗</planning><log>返回列表</log><action-type>Tap</action-type>' +
      '<action-param-json>' + JSON.stringify({ locate: { prompt, point: [500, 750] } }) + '</action-param-json>',
    '<planning>done</planning><complete success="true">已选中工件库</complete>',
    '<observation>已选中</observation><data-json>{"result":true}</data-json>',
    '{"point":[300,400]}', '<observation>已打开</observation><data-json>{"result":true}</data-json>',
  ]
  const model = platformModelOptions({ name: 'offline', family: 'qwen4' }, async () => {
    assert.ok(replies.length)
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...model })
  const events = []
  try {
    const result = await executeDesktopCase(agent, '离线窗口', sign(item), event => events.push(event),
      new AbortController().signal, { device })
    assert.ok(result.passed, result.actual)
    assert.equal(commands.filter(op => op === 'tap').length, 2)
    assert.deepEqual(events.map(e => e.outcome), ['passed', 'passed', 'passed', 'passed'])
    assert.equal(events[1].expected, item.preconditions)
    assert.equal(replies.length, 0)
  } finally { await agent.destroy() }
})

test('Windows and Android use Midscene decisions for preparation and formal actions without interpreting labels', async () => {
  for (const android of [true, false]) {
    const calls = []
    const item = fixture()
    const f = simulate(item, {
      async aiAct() {
        assert.equal(f.device.guardAction, undefined)
        for (const [kind, title] of [['Tap', '新建 JOB 对话框底部的「取消」按钮'], ['KeyboardPress', 'Escape']]) {
          await f.device.beforeDispatch(kind, { locate: { description: title }, keyName: title })
          calls.push(title)
        }
      },
      async aiTap() {
        const title = '删除确认框中的取消按钮'
        await f.device.beforeDispatch('Tap', { locate: { description: title } })
        calls.push(title)
      },
    }, android ? { checkAndroidApp() {} } : {})
    assert.ok((await f.run()).passed)
    assert.deepEqual(calls, ['新建 JOB 对话框底部的「取消」按钮', 'Escape', '删除确认框中的取消按钮'])
    assert.equal(f.device.beforeDispatch, undefined)
  }
})

test('positive visual assertion cannot bypass missing target evidence or an exhausted action budget', async () => {
  for (const peers of [[], ['192.0.2.2'], ['192.0.2.1', '192.0.2.2']]) {
    const f = simulate(sensorFixture(), {}, { readPeers: async () => peers })
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.equal(f.events.length, 2)
  }
  const g = simulate(fixture(), { async aiAct() {
    for (let i = 0; i < 3; i++) await g.device.beforeDispatch('Tap', { locate: { prompt: '展开' } })
  } })
  assert.equal((await g.run()).outcome, 'uncertain')
})

test('negative formal assertion stops the case, transport exceptions stay errors', async () => {
  const f = simulate(fixture(), { aiAssert: async s => ({ pass: s !== '保留两个空格' }) })
  assert.equal((await f.run()).outcome, 'failed')
  assert.equal(f.events.length, 7)
  const g = simulate(fixture(), { aiAct: async () => { throw new Error('test timeout') } })
  assert.equal((await g.run()).outcome, 'error')
  assert.equal(g.events.length, 1)
})

test('uncertain verification and preparation limits get fresh state on the sole retry', async () => {
  for (const legacy of [false, true]) {
    let restarts = 0
    const item = legacy ? sensorFixture() : fixture()
    const next = simulate(item, { async aiAct() {
      for (let i = 0; i < 2; i++) await next.device.beforeDispatch()
    } })
    const f = simulate(item, { async aiAct() {
      if (!legacy) for (let i = 0; i < 3; i++) await f.device.beforeDispatch()
    } }, { readPeers: async () => [], retry: {
      allowed: () => true,
      restart(failure) {
        assert.equal(failure.outcome, 'uncertain')
        assert.match(failure.actual, legacy ? /未能核实/ : /次数上限/)
        restarts++
        return { agent: next.mock, device: next.device, targetName: '窗口', readPeers: async () => ['192.0.2.1'] }
      },
    } })
    const result = await f.run()
    assert.equal(restarts, 1)
    assert.ok(result.passed, result.actual)
    assert.equal(f.events.filter(e => e.outcome === 'uncertain').length, 1)
    assert.equal(f.events.filter(e => e.step.startsWith('重试 · ')).length, 9)
    assert.equal(next.device.beforeDispatch, undefined)
  }
})

test('conditions have separate clocks and dispatch counts, including legacy documents', async () => {
  for (const grouped of [true, false]) {
    const item = fixture()
    item.preconditions += '\n已登录'
    item.policy.preparation = { max_actions: 10, timeout_seconds: 1 }
    item.midscene_yaml = item.midscene_yaml.replace('\ncases:', '\n  - aiAct: 登录\n  - aiAssert: 已登录\ncases:')
    if (grouped) item.yaml_precondition_starts = [0, 2]
    const clocks = []
    const f = simulate(sign(item), { async aiAct() {
      for (let i = 0; i < 10; i++) await f.device.beforeDispatch()
      await new Promise(resolve => setTimeout(resolve, 560))
    } }, { onPreparation(s) { if (s) clocks.push(s) } })
    const result = await f.run()
    assert.ok(result.passed, result.actual)
    assert.equal(clocks.length, 2)
    assert.ok(clocks.every(s => !s.aborted))
  }
})

test('preparation, assertion and list cleanup share one condition budget', async () => {
  const item = fixture()
  item.midscene_yaml = item.midscene_yaml.replace('\ncases:', '\n  - aiAct: 收起列表\ncases:')
  item.yaml_precondition_starts = [0]
  item.policy.preparation.max_actions = 1
  const f = simulate(sign(item), { async aiAct() { await f.device.beforeDispatch() } })
  assert.match((await f.run()).actual, /次数上限/)
  assert.equal(f.events.length, 3)
})

test('preparation timeout cancels the first model wait without cancelling the second attempt', async () => {
  const item = fixture()
  item.policy.preparation.timeout_seconds = 1
  const next = simulate(item)
  const attempts = []
  const f = simulate(item, { async aiAct(prompt, { abortSignal }) {
    await new Promise((resolve, reject) => {
      abortSignal.addEventListener('abort', () => reject(abortSignal.reason), { once: true })
    })
  } }, {
    onPreparation(signal) { if (signal) attempts.push(signal) },
    retry: { allowed: () => true, restart: () => ({ agent: next.mock, device: next.device, targetName: '窗口' }) },
  })
  const result = await f.run()
  assert.ok(result.passed, result.actual)
  assert.match(f.events[0].actual, /前置准备超时/)
  assert.deepEqual(attempts.map(s => s.aborted), [true, false])
  assert.ok(!f.controller.signal.aborted)
})

test('a fatal model error still prevents application restart', async () => {
  const g = simulate(fixture(), { async aiAct() { throw new Error('model access denied') } },
    { retry: { allowed: () => false, restart: () => assert.fail('unexpected restart') } })
  assert.equal((await g.run()).outcome, 'error')
})

test('literal dollar references survive SDK parsing without access to the host environment', async () => {
  const item = fixture()
  item.midscene_yaml = item.midscene_yaml.replace('value: A', () => 'value: "\\x24{CM_DOLLAR}{{PATH}}"')
  const parsed = await readNativeCase(sign(item), false)
  assert.equal(parsed.native.document.cases[0].definition.steps[0].input.value, '$' + '{{PATH}}')
})

test('incorrect hashes, missing steps, context overrides and custom nodes cannot run', async () => {
  const item = fixture()
  await assert.rejects(readNativeCase({ ...item, yaml_sha256: 'wrong' }, false))
  for (const bad of ['javascript: "throw 1"', 'setAIContext: {target: default, context: unsafe}',
    'aiTap: {prompt: 取消, options: {context: unsafe}}', 'my.customNode: ok', 'aiAssert: 通过']) {
    await assert.rejects(readNativeCase(sign({ ...item, midscene_yaml: item.midscene_yaml.replace('aiTap: 取消', bad) }), false), bad)
  }
  await assert.rejects(readNativeCase(sign({ ...item, midscene_yaml: item.midscene_yaml.replace('      - aiKeyboardPress: Space\n', '') }), false))
})

test('manual stop does not continue to later steps and same-module data is replaced', async () => {
  const item = fixture()
  const f = simulate(item)
  await f.run()
  await f.run({ ...item, test_data: '新数据' })
  assert.equal(f.contexts.length, 2)
  assert.ok(f.contexts[1].includes('新数据') && !f.contexts[1].includes('A  工位'))
  const stopped = simulate(item, { aiAct: async () => { stopped.controller.abort(new Error('手动停止')) } })
  await assert.rejects(stopped.run(), /手动停止/)
  assert.ok(stopped.events.length <= 1)
  assert.equal(stopped.device.beforeDispatch, undefined)
})

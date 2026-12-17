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
    item.skills.unshift({ id: 7, number: 1, kind: 'platform', body: '平台规则注入验证' })
    const result = await executeDesktopCase(agent, '离线窗口', item, e => events.push(e),
      new AbortController().signal, { device })
    assert.ok(result.passed, result.actual)
    assert.equal(events.length, 9)
    assert.equal(replies.length, 0)
    assert.ok(requests.every(q => ['平台规则注入验证', '概览注入验证', '编辑模块注入验证', '禁止删除记录', 'A  工位']
      .every(s => q.includes(s))))
    assert.ok(requests.every(q => !q.includes('不相关模块')))
    assert.deepEqual(commands.filter(c => ['text', 'key'].includes(c.op)), [
      { op: 'text', text: 'A', replace: true }, { op: 'key', key: 32 }, { op: 'key', key: 32 },
      { op: 'text', text: '工位', replace: false },
    ])
    assert.equal(device.guardAction, undefined)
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
    assert.equal(first.device.guardAction, undefined)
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

test('Midscene owns search and selection, only the selected device identity is read before connecting', async () => {
  const id = '192.0.2.2'
  const image = await sharp({ create: { width: 120, height: 100, channels: 3, background: 'white' } }).jpeg().toBuffer()
  const fixedScreen = { evidence: async () => image, screenshotBase64: async () => image.toString('base64') }
  const search = '左侧导航栏的「搜索传感器」按钮'
  const single = [{ id: '测试机', authorized: true }]
  const many = [{ id: '192.0.2.1', authorized: true }, { id, authorized: true }]
  const ok = { complete: true, devices: single, selectedId: '测试机', canConnect: true }
  const exact = { ...ok, devices: many, selectedId: id }
  for (const [ip, seen, reason] of [
    ['', ok], [id, exact],
    ['', exact, /多台/],
    ['', { ...ok, devices: [] }, /未发现/],
    ['', { ...ok, complete: false }, /加载完整/],
    ['', { ...ok, canConnect: false }, /可连接状态/],
    ['', { ...ok, devices: [{ id: '测试机', authorized: false }] }, /授权目标/],
    ['', { ...ok, selectedId: '另一台' }, /授权目标/],
    [id, { ...exact, selectedId: '192.0.2.1' }, /授权目标/],
    [id, { ...exact, devices: [many[1], many[1]] }, /授权目标/],
    [id, ok, /授权目标/],
  ]) {
    const calls = []
    const f = simulate(skillFixture(ip), {
      async aiQuery(prompt) {
        assert.doesNotMatch(prompt, /红圈|坐标|点击位置/)
        calls.push('identity')
        return seen
      },
      async aiAct() {
        for (const description of [search, '刷新', '设备卡片 ' + (ip || '测试机') + ' 未连接', '连接传感器']) {
          await f.device.guardAction('Tap', { locate: { description, center: [69, 219] } })
          calls.push(description)
        }
      },
    })
    Object.assign(f.device, fixedScreen)
    const r = await f.run()
    assert.deepEqual(calls, [search, '刷新', '设备卡片 ' + (ip || '测试机') + ' 未连接', 'identity', ...(reason ? [] : ['连接传感器'])])
    if (!reason) assert.ok(r.passed, r.actual)
    else {
      assert.equal(r.outcome, 'uncertain')
      assert.match(r.actual, reason)
      assert.equal(f.events.length, 1)
    }
  }
  const reuse = simulate(skillFixture(id), { aiQuery: async () => ({ connectedIp: '192.0.2.1' }) })
  assert.match((await reuse.run()).actual, /目标 IP/)
  const repeat = simulate(skillFixture(), { aiQuery: async () => ok, async aiAct() {
    for (let i = 0; i < 2; i++) await repeat.device.guardAction('Tap', { locate: { prompt: '连接传感器' } })
  } })
  Object.assign(repeat.device, fixedScreen)
  assert.match((await repeat.run()).actual, /重复连接/)
  repeat.device.screenshotBase64 = async () => (await sharp(image).negate().toBuffer()).toString('base64')
  assert.match((await repeat.run()).actual, /界面已变化/)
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
  const identity = '<data-json>' + JSON.stringify({
    complete: true, devices: [{ id: '测试台', authorized: true }], selectedId: '测试台', canConnect: true,
  }) + '</data-json>'
  const replies = [tap('左侧导航栏的「搜索传感器」按钮'), tap('测试台'), tap('连接传感器'), identity, '<planning>done</planning><complete success="true">ok</complete>',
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
        await f.device.guardAction('Tap', { locate: { prompt } })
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

test('a sensor grant cannot be reused on another target, after a connection, or on a different goal', async () => {
  for (const [peers, taps] of [
    [[], ['传感器卡片 192.0.2.2']], [['192.0.2.2'], ['搜索传感器']],
    [['192.0.2.1'], ['连接传感器']], [[], ['断开连接']], [[], ['开启激光']],
    [[], ['连接传感器']], [[], ['传感器卡片 192.0.2.1', '连接传感器', '连接传感器']],
  ]) {
    const f = simulate(sensorFixture(), { async aiAct() {
      for (const prompt of taps) await f.device.guardAction('Tap', { locate: { prompt } })
    } }, { readPeers: async () => peers })
    assert.equal((await f.run()).outcome, 'uncertain', taps.join(','))
    assert.equal(f.events.length, 1)
  }
  const g = simulate(fixture(), { async aiAct() {
    await g.device.guardAction('Tap', { locate: { prompt: '连接传感器' } })
  } })
  assert.equal((await g.run()).outcome, 'uncertain')
})

test('positive visual assertion cannot bypass missing target evidence or an exhausted action budget', async () => {
  for (const peers of [[], ['192.0.2.2'], ['192.0.2.1', '192.0.2.2']]) {
    const f = simulate(sensorFixture(), {}, { readPeers: async () => peers })
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.equal(f.events.length, 2)
  }
  const g = simulate(fixture(), { async aiAct() {
    for (let i = 0; i < 3; i++) await g.device.guardAction('Tap', { locate: { prompt: '展开' } })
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

test('a rejected action or transport error cannot trigger a retry or open a new session', async () => {
  let restarts = 0
  const retry = { allowed: () => true, restart() { restarts++; throw new Error('unexpected restart') } }
  const f = simulate(fixture(), { async aiAct() {
    await f.device.guardAction('Tap', { locate: { prompt: '删除' } })
  } }, { retry })
  assert.equal((await f.run()).outcome, 'uncertain')
  const g = simulate(fixture(), { async aiAct() { throw new Error('model service offline') } },
    { retry: { ...retry, allowed: () => false } })
  assert.equal((await g.run()).outcome, 'error')
  assert.equal(restarts, 0)
})

test('literal dollar references survive SDK parsing without access to the host environment', async () => {
  const item = fixture()
  item.midscene_yaml = item.midscene_yaml.replace('value: A', () => 'value: "\\x24{CM_DOLLAR}{{PATH}}"')
  const parsed = await readNativeCase(sign(item), false)
  assert.equal(parsed.native.document.cases[0].definition.steps[0].input.value, '$' + '{{PATH}}')
})

test('unapproved writes, missing steps, context overrides and custom nodes cannot run', async () => {
  const item = fixture()
  const f = simulate(item, { aiAct: async () => { await f.device.guardAction('Tap', { locate: { prompt: '删除' } }) } })
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.equal(f.events.length, 1)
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
  assert.equal(stopped.device.guardAction, undefined)
})

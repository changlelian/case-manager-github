import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { listGoal, comparisonRule, listFact } from './list-goal.mjs'
import { joinPages } from './list-preparation.mjs'
import { pointUnchanged } from './step-evidence.mjs'
import { sensorRequirement } from './sensor-setup.mjs'
import { libraryFixture } from './preparation-fixture.mjs'

const image = await sharp(Buffer.from('<svg width="240" height="120" xmlns="http://www.w3.org/2000/svg"><rect width="240" height="120" fill="white"/><path d="M90 40 L100 50 L110 40" stroke="black" stroke-width="3"/></svg>')).jpeg().toBuffer()
const rule = (id, status = 'pass') => ({ id, status, reason: status === 'pass' ? '' : '页面未打开' })
const ready = { checks: [rule(1)], next: 1 }
const missing = { checks: [rule(1, 'violation')], next: 1 }
const safe = { safe: true, exact: true, inModule: true }
const assertion = { checks: [{ id: 1, status: 'pass', frames: [1], actual: '预期已满足' }] }

function fixture(replies, options = {}) {
  const controller = new AbortController()
  const events = [], taps = [], acts = [], prompts = [], report = []
  const task = {
    skills: [{ kind: 'module', module: '列表', body: '列表入口在首页' }],
    actions: ['查看指定条目'], preconditions: '列表页面已打开', expected: '条目可见', test_data: 'A', module: '列表',
    policy: { check_preconditions: true, verification: 'final',
      preparation: { targets: ['首页', '列表'], max_actions: 5, timeout_seconds: 120, ...options } },
  }
  let lastPage
  const ask = async prompt => {
    prompts.push(prompt)
    if (prompt.startsWith('独立复读')) {
      if (replies[0]?.independent) return replies.shift().independent
      return { ...lastPage, count: lastPage.items.length }
    }
    assert.ok(replies.length, 'unexpected model request')
    const reply = replies.shift()
    if (reply.kind === 'list') lastPage = reply
    return reply
  }
  const agent = {
    setAIContext() {}, aiQuery: ask, createInsight: () => ({ aiQuery: ask }),
    aiLocate: async () => ({ center: [100, 45] }),
    aiAct: async prompt => { acts.push(prompt) },
    recordToReport: async (title, entry) => report.push([title, entry]),
  }
  const device = {
    screenshotBase64: async () => image.toString('base64'),
    actionSpace: () => [{ name: 'Tap', call: async ({ locate }) => taps.push(locate.description) }],
  }
  const env = { device, capture: async () => image, checkWindow: async () => {} }
  const run = () => executeDesktopCase(agent, '测试客户端', task, event => events.push(event), controller.signal, env)
  return { run, events, taps, acts, task, controller, prompts, agent, env, report }
}

const dynamic = { mode: 'case', targets: undefined }
const planned = { ...dynamic, planner: 'midscene', max_actions: 10, timeout_seconds: 180 }
const pageGate = { ...safe, related: true, kind: 'page' }
const suggest = (label, condition_id = 1, kind = 'page') => ({
  ...missing, next: { condition_id, label, kind },
})

test('case goals alone drive the next visible navigation, including Android and unlisted controls', async () => {
  const checks = [rule(1), rule(2), rule(3, 'violation')]
  const f = fixture([
    { ...suggest('档案中心', 3), checks }, pageGate,
    { ...suggest('客户目录', 3, 'tab'), checks }, { ...pageGate, kind: 'tab' },
    { checks: [rule(1), rule(2), rule(3)] }, assertion,
    { checks: [rule(1), rule(2)] }, assertion,
  ], dynamic)
  f.task.preconditions = '已登录<br/>客户目录可见'
  f.task.policy.ready_condition = ['主界面加载完成']
  f.env.checkAndroidApp = async () => {}
  const first = await f.run()
  assert.equal(first.passed, true)
  assert.deepEqual(f.taps, ['档案中心', '客户目录'])
  assert.equal(f.acts.length, 1)
  const context = JSON.parse(f.prompts[0].split('\n').at(-1))
  assert.equal(context.targets, undefined)
  assert.deepEqual(context.rules.map(rule => rule.text), ['主界面加载完成', '已登录', '客户目录可见'])
  assert.deepEqual(context.rules.map(rule => rule.field), ['ready_condition', 'preconditions', 'preconditions'])
  assert.equal(f.events[1].expected, '客户目录可见')
  assert.equal(f.events[3].expected, '客户目录可见')
  assert.deepEqual(JSON.parse(f.prompts[2].split('\n').at(-1)).attempted, ['档案中心'])
  f.task.preconditions = '查询页可见'
  assert.equal((await f.run()).passed, true)
  assert.equal(f.taps.length, 2)
  assert.equal(f.acts.length, 2)
  assert.match(f.events.at(-2).expected, /查询页可见/)
})

test('dynamic preparation rejects extra commands, blocked actions and uncorroborated navigation', async () => {
  for (const replies of [
    [suggest('删除记录')], [suggest('连接设备')], [suggest('首页', 99)],
    [suggest('首页', 1, 'input')], [{ ...missing, next: { ...suggest('首页').next, x: 50 } }],
    [{ ...missing, next: 1 }], [suggest('首页'), safe], [suggest('首页'), { ...pageGate, related: false }],
    [suggest('首页'), { ...pageGate, kind: 'tab' }], [suggest('首页'), { ...pageGate, safe: false }],
  ]) {
    const f = fixture(replies, dynamic)
    assert.ok(['blocked', 'uncertain'].includes((await f.run()).outcome))
    assert.equal(f.taps.length, 0)
    assert.equal(f.acts.length, 0)
  }
})

test('a met condition, a failed readiness rule or an already tried target cannot authorize another tap', async () => {
  for (const status of ['pass', 'violation']) {
    const f = fixture([{ ...suggest('首页', status === 'pass' ? 1 : 2),
      checks: [rule(1, status), rule(2, 'violation')] }], dynamic)
    f.task.policy.ready_condition = ['主页面加载完成']
    assert.equal((await f.run()).outcome, 'blocked')
    assert.deepEqual(f.taps, [])
  }
  const passed = fixture([{ ...suggest('首页'), checks: [rule(1), rule(2, 'violation')] }], dynamic)
  passed.task.preconditions = '首页可见\n列表展开'
  assert.equal((await passed.run()).outcome, 'blocked')
  assert.deepEqual(passed.taps, [])
  const f = fixture([suggest('首页'), pageGate, suggest('首页')], dynamic)
  assert.equal((await f.run()).outcome, 'blocked')
  assert.deepEqual(f.taps, ['首页'])
  assert.deepEqual(f.acts, [])
})

test('Midscene changes route after two unchanged screens without dispatching the same menu again', async () => {
  const f = fixture([suggest('首页'), pageGate, suggest('档案'), pageGate, suggest('首页'),
    suggest('列表'), pageGate, ready, assertion], planned)
  const result = await f.run()
  assert.equal(result.passed, true)
  assert.deepEqual(f.taps, ['首页', '档案', '列表'])
  assert.equal(f.acts.length, 1)
  const { plan } = JSON.parse(f.prompts[4].split('\n').at(-1))
  assert.equal(plan.changeRoute, true)
  assert.deepEqual(plan.avoid, ['首页', '档案'])
  assert.equal(plan.clicksLeft, 8)
  assert.ok(f.events.find(event => event.actual.includes('没有进展')))
})

test('a failed location can replan via one native target, but a failed safety gate never does', async () => {
  const f = fixture([suggest('主页'), suggest('列表'), pageGate, ready, assertion], planned)
  f.env.device.controls = async () => [{ enabled: true, role: 'Button', x: 75, y: 30, w: 50, h: 30,
    label: createHash('sha256').update('列表').digest('hex') }]
  f.agent.aiLocate = async () => null
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['列表'])
  const unsafe = fixture([suggest('主页'), { ...pageGate, safe: false }], planned)
  assert.equal((await unsafe.run()).outcome, 'uncertain')
  assert.deepEqual(unsafe.taps, [])
  assert.deepEqual(unsafe.acts, [])
})

test('a loading condition can wait for a fresh check without using a click or skipping skill readiness', async () => {
  const wait = { checks: [rule(1, 'uncertain')], next: { condition_id: 1, kind: 'wait' } }
  const f = fixture([wait, ready, assertion], planned)
  assert.equal((await f.run()).passed, true)
  assert.equal(f.taps.length, 0)
  assert.equal(JSON.parse(f.prompts[1].split('\n').at(-1)).plan.waitsLeft, 2)
  const other = fixture([{ ...wait, checks: [rule(1, 'violation'), rule(2)] }], planned)
  other.task.policy.ready_condition = ['主窗口必须可见']
  assert.equal((await other.run()).outcome, 'blocked')
  assert.equal(other.acts.length, 0)
})

test('case planning caps one target at three and terminates rejected proposals', async () => {
  const refresh = suggest('刷新', 1, 'refresh')
  const f = fixture([...Array(3).fill([refresh, { ...pageGate, kind: 'refresh' }]).flat(), ...Array(4).fill(refresh)], planned)
  let i = 0
  f.env.capture = async () => ++i % 2 ? image : await sharp(image).negate().jpeg().toBuffer()
  assert.match((await f.run()).actual, /已尝试三次/)
  assert.deepEqual(f.taps, ['刷新', '刷新', '刷新'])
  assert.equal(f.acts.length, 0)
})

test('legacy snapshots never accept new free-choice proposals', async () => {
  const f = fixture([suggest('档案中心')])
  assert.equal((await f.run()).outcome, 'blocked')
  assert.equal(f.taps.length, 0)
})

test('prepare once, recheck after every click and skip navigation on the next ready case', async () => {
  const f = fixture([missing, safe, missing, safe, ready, assertion, ready, assertion])
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['首页', '列表'])
  assert.equal(f.acts.length, 1)
  assert.match(f.acts[0], /当前操作：查看指定条目/)
  assert.deepEqual(f.events.map(e => e.step), ['前置条件初检', '前置条件准备 1', '前置条件复查 1', '前置条件准备 2', '前置条件复查 2', '步骤 1 · 查看指定条目'])
  assert.equal(f.report.length, 5)
  assert.ok(f.events.every(e => e.screenshot === image))
  assert.equal((await f.run()).passed, true)
  assert.equal(f.taps.length, 2)
  assert.equal(f.acts.length, 2)
  assert.match(f.events.at(-2).actual, /无需准备/)
})

test('one allowed click cannot bypass the final check, a blocked case never starts formal steps', async () => {
  const f = fixture([missing, safe, missing, ready, assertion], { max_actions: 1 })
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /上限/)
  assert.deepEqual(f.taps, ['首页'])
  assert.equal(f.acts.length, 0)
  assert.equal(f.events.at(-1).rule_issues[0].field, 'preconditions')
  assert.equal((await f.run()).passed, true)
})

test('invalid proposals, unsafe points, unverified status and hard readiness rules cannot dispatch input', async () => {
  for (const [replies, outcome] of [
    [[{ ...missing, next: 99 }], 'blocked'],
    [[{ checks: [], next: 1 }], 'uncertain'],
    [[{ checks: [rule(1, 'uncertain')], next: 0 }], 'uncertain'],
    [[missing, { ...safe, exact: false }], 'uncertain'],
    [[missing, { ...safe, safe: false }], 'uncertain'],
    [[{ checks: [rule(1, 'violation'), rule(2)], next: 1 }], 'blocked'],
  ]) {
    const f = fixture(replies)
    if (replies[0].checks.length === 2) f.task.policy.ready_condition = ['应用必须就绪']
    assert.equal((await f.run()).outcome, outcome)
    assert.deepEqual(f.taps, [])
    assert.deepEqual(f.acts, [])
  }
  const invalid = fixture([], { targets: ['删除'] })
  await assert.rejects(invalid.run, /配置无效/)
})

test('navigation and formal actions have separate prohibition checks', async () => {
  const f = fixture([missing, missing])
  f.task.policy.forbidden_actions = ['禁止打开首页']
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(f.prompts[1], /仅点击只读导航控件/)
  assert.equal(f.events.at(-1).rule_issues[0].field, 'forbidden_actions')
  assert.equal(f.taps.length, 0)
  assert.equal(f.acts.length, 0)
})

const picker = (label = '支架15', kind = 'list') => ({
  checks: [rule(1), rule(2, 'uncertain')], picker: { label, kind },
})
const listSuggestion = (kind, id = 2) => ({
  checks: picker().checks, next: { kind, condition_id: id, label: '支架15' },
})
const trigger = expanded => ({ ...safe, kind: 'dropdown', related: true, expanded,
  arrow: expanded ? 'up' : 'down', optionsVisible: expanded })
const page = (items, top = true, bottom = true, current = '支架15') =>
  ({ ...safe, related: true, kind: 'list', clear: true, current, items, top, bottom, singlePage: top && bottom })
const rechecked = (current = '支架15') => ({ checks: [rule(1), rule(2)], current, collapsed: true })
const listChecked = { checks: [rule(1)], current: '支架15', collapsed: true }
const option = { ...safe, related: true, kind: 'option', value: '基准库A' }
const reset = { ...safe, related: true, kind: 'menu', expanded: true }
const firstPage = page(['支架15', '夹具01'], true, false)
const lastPage = page(['夹具01', '基准库A'], false, true)
const all = page(['支架15', '夹具01', '基准库A'])

const otherImage = await sharp(image).flop().jpeg().toBuffer()
function lists(replies, { mode = 'select', target = '夹具03', select = false, moves = [] } = {}) {
  const f = fixture(replies, { ...dynamic, list_mode: mode })
  f.task.preconditions = '1、测试传感器已连接，激光已关闭。\n2、' +
    (select ? '右侧当前库为“基准库A”，含 JOB 1。' : '列表里没有“' + target + '”。')
  f.task.test_data = '工件库名称　' + target + '\n操作员　王工'
  f.scrolls = []
  const actions = f.env.device.actionSpace()
  let frame = image
  f.env.device.screenshotBase64 = async () => frame.toString('base64')
  f.env.device.actionSpace = () => [...actions, { name: 'Scroll', call: async arg => {
    f.scrolls.push(arg.direction)
    if (moves[0] === arg.direction) {
      moves.shift()
      frame = frame === image ? otherImage : image
    }
  } }]
  return f
}

test('task 47 · 10617 normalizes next.kind picker, checks the complete list and enters the formal case', async () => {
  const checks = [rule(1), rule(2), rule(3), rule(4, 'uncertain')]
  const reply = { checks, next: { condition_id: 4, kind: 'picker', label: '基准库A' }, collapsed: true }
  const f = lists([reply, trigger(false), page(['系统预留', '基准库A'], true, true, '基准库A'),
    trigger(true), { checks: checks.slice(0, 3), current: '基准库A', collapsed: true }, assertion])
  f.task.policy.ready_condition = ['应用窗口正确。画面已就绪。']
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['基准库A', '基准库A'])
  assert.ok(f.events.some(e => e.actual.includes('picker → dropdown')))
  assert.ok(f.events.some(e => e.actual.includes('不含「夹具03」')))
  assert.equal(f.acts.length, 1)
})

test('task 47 · 10618 missing current and collapsed fields trigger observation only, keeping list facts', async () => {
  const f = lists([listSuggestion('dropdown'), trigger(true), all, trigger(true),
    { checks: [rule(1)], next: null }, listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  const retry = JSON.parse(f.prompts.at(-2).split('\n').at(-1))
  assert.match(retry.plan.feedback, /current.*collapsed/)
  assert.deepEqual(retry.snapshot.items, all.items)
  assert.deepEqual(f.taps, ['支架15'])
  assert.equal(f.events.filter(e => e.step.includes('读取列表')).length, 1)
})

test('unsupported instructions can be corrected without authorizing or blacklisting their target', async () => {
  const f = lists([listSuggestion('unsupported'), listSuggestion('list'),
    trigger(false), all, trigger(true), listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  const { plan } = JSON.parse(f.prompts[1].split('\n').at(-1))
  assert.equal(plan.replansLeft, 2)
  assert.match(plan.feedback, /unsupported/)
  assert.deepEqual(plan.avoid, [])
  assert.deepEqual(f.taps, ['支架15', '支架15'])
})

test('picker aliases do not cross condition, target, capability or three-replan boundaries', async () => {
  for (const invalid of [
    listSuggestion('picker', 1), listSuggestion('list', 88),
    { ...picker(), next: { kind: 'picker', label: '不同目标', condition_id: 2 } },
    { ...picker(), next: { kind: 'picker', label: { trim: 1 }, condition_id: 2 } },
    { ...picker(), picker: { kind: 'dropdown', label: '支架15', coordinates: [1, 2] } },
    { checks: picker().checks, next: 'click(1, 2)' },
  ]) {
    const f = lists(Array(4).fill(invalid))
    Object.assign(f.task.policy.preparation, planned)
    const result = await f.run()
    assert.match(result.actual, /重新规划已达 3 次上限/)
    assert.equal(f.prompts.length, 4)
    assert.equal(f.taps.length + f.acts.length, 0)
  }
  const disabled = fixture(Array(4).fill(suggest('支架15', 1, 'picker')), planned)
  assert.equal((await disabled.run()).outcome, 'uncertain')
  assert.deepEqual(disabled.taps, [])
})

test('read and exact selection are checked independently, even if the current record differs', async () => {
  const f = lists([listSuggestion('picker'), ready, trigger(true), all, ready, option,
    rechecked('基准库A'), ready, assertion], { select: true })
  f.task.policy.forbidden_actions = ['只允许在指定环境内操作']
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  const gates = f.prompts.filter(p => p.startsWith('禁止操作检查'))
  const scopes = gates.map(p => JSON.parse(p.split('\n').at(-1)).preparationOperation)
  assert.deepEqual(scopes.map(scope => scope?.kind), ['read', 'select', undefined])
  assert.equal(scopes[1].target, '基准库A')
  assert.equal(scopes[1].foundExactMatch, true)
  assert.match(gates[0], /单凭名称不同不能推断测试环境错误/)
  assert.doesNotMatch(gates[2], /单凭名称不同/)
  assert.deepEqual(f.taps, ['基准库A'])
  const blocked = lists([listSuggestion('picker'), missing], { select: true })
  Object.assign(blocked.task.policy.preparation, planned)
  blocked.task.policy.forbidden_actions = ['禁止打开列表']
  assert.equal((await blocked.run()).outcome, 'blocked')
  assert.deepEqual(blocked.taps, [])
})

test('an unclear picker is observed again before any input, an already open list is not toggled', async () => {
  const f = lists([picker('支架15', 'dropdown'), { ...safe, kind: 'dropdown', related: true },
    trigger(true), all, trigger(true), listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  assert.ok(f.events.some(e => e.step.includes('控件复核')))
  assert.deepEqual(f.taps, ['支架15'])
})

test('a visual-only picker handles the SDK element-not-found error and never scrolls before reopening', async () => {
  const f = lists([picker(), trigger(false), trigger(false), trigger(false), all, trigger(true), listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  let missed = 0
  f.agent.aiLocate = async prompt => {
    if (prompt.includes('中间一行') && missed++ < 2) {
      assert.deepEqual(f.scrolls, [])
      throw new Error('Element not found : list')
    }
    return { center: [100, 45] }
  }
  assert.equal((await f.run()).passed, true)
  assert.ok(f.events.some(e => e.actual.includes('仍收起')))
  assert.equal(f.taps.length, 3)
})

test('a relocated arrow outside the original native control cannot receive a second tap', async () => {
  const f = lists([picker(), trigger(false), trigger(false)])
  Object.assign(f.task.policy.preparation, planned)
  f.env.device.controls = async () => [{ role: 'ComboBox', enabled: true, expanded: false,
    label: createHash('sha256').update('支架15').digest('hex'), x: 68, y: 25, w: 100, h: 40 }]
  f.agent.aiLocate = async () => ({ center: [212, 45] })
  assert.match((await f.run()).actual, /不在原下拉框内/)
  assert.deepEqual(f.taps, ['支架15'])
  assert.deepEqual(f.acts, [])
})

test('an unchanged closed native picker allows a guarded retry on its arrow', async () => {
  const f = lists([picker(), trigger(false), trigger(false), all, trigger(true), listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  f.env.device.controls = async () => [{ role: 'ComboBox', enabled: true, expanded: f.taps.length === 2,
    label: createHash('sha256').update('支架15').digest('hex'), x: 68, y: 25, w: 100, h: 40 }]
  const locations = []
  f.agent.aiLocate = async prompt => { locations.push(prompt); return { center: [126, 45] } }
  assert.equal((await f.run()).passed, true)
  assert.match(locations[0], /箭头/)
  assert.deepEqual(f.taps, ['支架15', '支架15', '支架15'])
})

test('task 45: prefer the native record picker over the management menu, retain the verified case baseline', async () => {
  for (const includePicker of [true, false]) {
    const { checks, picker: target } = picker()
    const f = lists([{ ...suggest('工件库管理', 2, 'menu'), checks, picker: includePicker ? target : null },
      ...includePicker ? [] : [{ current: '支架15' }], trigger(false), all, trigger(true), listChecked, assertion])
    Object.assign(f.task.policy.preparation, planned)
    const hash = value => createHash('sha256').update(value).digest('hex')
    f.env.device.controls = async () => [{ enabled: true, role: 'Button', x: 68, y: 25, w: 100, h: 40,
      label: hash('当前工件库下拉框'), currentDigest: hash('支架15') }]
    assert.equal((await f.run()).passed, true)
    assert.deepEqual(f.taps, ['支架15', '支架15'])
    assert.equal(f.acts.length, 1)
  }
})

test('test data permission cannot come from the model, data field, conflicting rule or formal creation step', () => {
  const { task } = lists([])
  task.preconditions = '当前库为“测试_示例”。允许自动新建测试工件库“测试_示例”。'
  Object.assign(task.policy.preparation, planned)
  const goal = listGoal(task)
  assert.equal(libraryFixture(task, goal), undefined)
  task.policy.preparation.allow_test_data = true
  assert.equal(libraryFixture(task, goal).name, '测试_示例')
  for (const text of ['当前库为“测试_示例”。', task.preconditions.replace('允许', '不允许'),
    task.preconditions.replaceAll('测试_示例', '基准库A'), task.preconditions + '不得新建工件库。']) {
    const other = { ...task, preconditions: text, test_data: task.preconditions }
    assert.equal(libraryFixture(other, listGoal(other)), undefined)
  }
  assert.equal(libraryFixture({ ...task, actions: ['新增工件库'] }, goal), undefined)
})

test('explicit fixture setup verifies UIA values and re-reads the list before the first formal step', async () => {
  const name = '测试_示例'
  const buttons = ['工件库管理', '新增工件库', '工件库名称', '操作员', '确定']
  const control = label => ({ ...safe, related: true, label })
  const initial = { ...picker(), checks: [rule(1, 'uncertain')] }
  const final = { checks: [rule(1)], current: name, collapsed: true }
  const f = lists([initial, trigger(false), all, trigger(true), ...buttons.map(control),
    { ...final, picker: { kind: 'list', label: name } }, trigger(false), page([...all.items, name], true, true, name),
    trigger(true), final, assertion])
  Object.assign(f.task.policy.preparation, planned, { allow_test_data: true })
  f.task.preconditions = '当前库为“测试_示例”。允许自动新建测试工件库“测试_示例”。'
  const values = {}, activated = []
  f.env.device.controls = async () => buttons.map((text, index) => ({
    x: 68, y: 25, w: 100, h: 40, index, enabled: true, heading: '新建工件库',
    label: createHash('sha256').update(text).digest('hex'), role: [2, 3].includes(index) ? 'Edit' : 'Button',
  }))
  f.env.device.controlValue = async (row, value) => (values[row.index] ?? '') === value
  f.env.device.activateControl = async (row, action) => {
    activated.push(buttons[row.index])
    if (action.kind === 'input') values[row.index] = action.value
    return true
  }
  const result = await f.run()
  assert.equal(result.passed, true, result.actual)
  assert.deepEqual(activated, buttons)
  assert.deepEqual(values, { 2: name, 3: '自动化测试' })
  assert.deepEqual(f.taps, ['支架15', '支架15', name, name])
  assert.equal(f.acts.length, 1)
})

test('task 44: use exact list facts after closing without skipping compound conditions or skill rules', () => {
  const goal = { absent: ['夹具04'], record: true }
  const snapshot = { current: '夹具03', items: ['系统预留', '基准库A', '夹具03'], count: 3 }
  const fact = text => listFact({ field: 'preconditions', text }, goal, snapshot)
  assert.match(fact('2、列表里没有“夹具04”。'), /不含「夹具04」/)
  assert.match(fact('已记录原库名清单和总数 N。'), /N = 3/)
  assert.match(fact('3、本次新名称在列表中不存在。'), /夹具04/)
  for (const text of ['列表里没有“夹具03”。', '列表里没有“夹具04”，且激光已关闭。', '当前库为“基准库A”，含 JOB 1。',
    '列表里没有“夹具040”。', '已记录原库名清单和总数 N，并保存为文件。']) assert.equal(fact(text), undefined)
  const text = '列表里没有“夹具04”。'
  assert.equal(listFact({ field: 'ready_condition', text }, goal, snapshot), undefined)
  assert.equal(listFact({ field: 'preconditions', text }, goal, { ...snapshot, count: 2 }), undefined)
})

test('task 44: a missed row is read again and the closed screenshot is not asked to prove absence', async () => {
  const full = page(['系统预留', '基准库A', '夹具03'], true, true, '夹具03')
  const partial = { ...full, items: full.items.slice(1) }
  const f = lists([picker('夹具03'), trigger(false), partial, { independent: { ...full, count: 3 } }, full,
    trigger(true), { ...listChecked, current: '夹具03' }, assertion], { target: '夹具04' })
  assert.equal((await f.run()).passed, true)
  const prompt = f.prompts.find(p => p.includes('"verifiedListFacts"'))
  const { rules, snapshot, verifiedListFacts } = JSON.parse(prompt.split('\n').at(-1))
  assert.deepEqual(rules.map(r => r.text), ['1、测试传感器已连接，激光已关闭。'])
  assert.deepEqual(snapshot.items, full.items)
  assert.match(verifiedListFacts[0], /3 项，不含「夹具04」/)
  assert.deepEqual(f.taps, ['夹具03', '夹具03'])
  assert.equal(f.events.filter(e => e.step.includes('列表重试')).length, 1)
  assert.equal(f.acts.length, 1)
})

test('an unresolved list read reopens the original picker once and never repeats a formal action', async () => {
  const mismatch = { independent: { ...all, count: 3, items: [...all.items].reverse() } }
  const f = lists([picker(), trigger(false), all, mismatch, all, mismatch, trigger(true),
    trigger(false), all, trigger(true), listChecked, assertion])
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, Array(4).fill('支架15'))
  assert.equal(f.events.filter(e => e.step.includes('列表重试')).length, 2)
  assert.equal(f.acts.length, 1)
})

test('a third inconsistent read stops without recording a baseline or starting a case', async () => {
  const mismatch = { independent: { ...all, count: 2 } }
  const f = lists([picker(), trigger(false), all, mismatch, all, mismatch, trigger(true),
    trigger(false), all, mismatch, trigger(true)])
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.match(result.actual, /已重试 2 次/)
  assert.equal(f.events.some(e => e.step.includes('清单记录')), false)
  assert.equal(f.taps.length, 4)
  assert.deepEqual(f.acts, [])
})

test('a same-list request can reopen after closing without repeating selection or ignoring a JOB mismatch', async () => {
  const again = { ...rechecked('基准库A'), checks: [rule(1), rule(2, 'uncertain')],
    next: { condition_id: 2, label: '基准库A', kind: 'menu' } }
  const mismatch = { ...again, checks: [rule(1), { id: 2, status: 'violation', reason: '显示 JOB 11，要求 JOB 1' }] }
  const f = lists([picker(), trigger(false), all, option, again, trigger(false), { ...all, current: '基准库A' },
    trigger(true), mismatch], { select: true })
  f.task.preconditions = '已连接。\n当前库为“基准库A”，JOB 列表含 JOB 1。'
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /JOB 11/)
  assert.equal(f.events.filter(e => e.actual.includes('选择「基准库A」')).length, 1)
  assert.equal(f.events.filter(e => e.step.includes('列表重试')).length, 1)
  assert.equal(f.acts.length, 0)
})

test('task 43: a freshly verified list remains open even if the second model response says false', async () => {
  const f = lists([picker(), trigger(false), all, { ...safe, kind: 'dropdown', related: true, expanded: false },
    listChecked, assertion])
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['支架15', '支架15'])
  assert.ok(f.events.some(e => e.actual.includes('刚读取的选项列表仍在原位')))
})

test('task 43: distinguish the selected record from a visible option, reuse the open picker and report missing data', async () => {
  const label = name => createHash('sha256').update(name).digest('hex')
  const row = { role: 'Button', enabled: true, label: label('当前工件库下拉框'), currentDigest: label('系统预留'),
    x: 68, y: 25, w: 100, h: 40, expanded: true }
  const f = lists([picker('E2E_TEST_LIB_08'), { current: '系统预留' }, { ...trigger(true), expanded: false },
    page(['系统预留', 'E2E_TEST_LIB_08'], true, true, '系统预留'), trigger(true)], { select: true })
  f.env.device.controls = async () => [row]
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /未找到「基准库A」/)
  assert.deepEqual(f.taps, ['系统预留'])
  assert.ok(f.events.some(e => e.step.includes('复用展开列表') && e.actual.includes('Windows 控件属性')))
  assert.deepEqual(f.acts, [])
})

test('unknown, changed or unsafe dropdown controls never authorize an input', async () => {
  const weak = { ...safe, related: true, kind: 'dropdown', expanded: false }
  for (const gate of [weak, { ...weak, expanded: null }, { ...trigger(true), exact: false },
    { ...trigger(false), safe: false }, { ...trigger(true), arrow: 'down' }]) {
    const f = lists([picker(), gate])
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.deepEqual(f.taps, [])
    assert.deepEqual(f.acts, [])
  }
  const f = lists([picker(), weak])
  let reads = 0
  f.env.device.controls = async () => [{ role: 'ComboBox', enabled: true, x: 68, y: 25, w: 100, h: 40,
    label: createHash('sha256').update('支架15').digest('hex'), expanded: ++reads > 1 }]
  assert.match((await f.run()).actual, /状态或位置已变化/)
  assert.deepEqual(f.taps, [])
})

test('an open UIA picker blocks formal actions even when readiness claims it is closed', async () => {
  const f = lists([{ ...rechecked('基准库A'), picker: picker('基准库A').picker }], { select: true })
  f.env.device.controls = async () => [{ role: 'ComboBox', enabled: true, expanded: true,
    label: createHash('sha256').update('基准库A').digest('hex') }]
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.match(result.actual, /仍展开/)
  assert.deepEqual(f.taps, [])
  assert.deepEqual(f.acts, [])
})

test('a second visual guess that disagrees with the selected value digest cannot trigger a click', async () => {
  const f = lists([picker(), { current: '其他选项' }])
  f.env.device.controls = async () => [{ role: 'Button', enabled: true,
    label: createHash('sha256').update('当前工件库下拉框').digest('hex'),
    currentDigest: createHash('sha256').update('系统预留').digest('hex') }]
  assert.match((await f.run()).actual, /当前值与 Windows 控件不一致/)
  assert.deepEqual(f.taps, [])
  assert.deepEqual(f.acts, [])
})

test('10617 a blank point alongside list text permits scrolling but never a tap or stale frame', async () => {
  const frame = async y => (await sharp(Buffer.from(
    '<svg width="2560" height="1440" xmlns="http://www.w3.org/2000/svg"><rect x="1810" y="' +
    y + '" width="90" height="20" fill="white"/></svg>')).jpeg().toBuffer()).toString('base64')
  const before = await frame(480), after = await frame(430), blank = await frame(900)
  assert.equal(await pointUnchanged(before, before, 2093, 490), false)
  assert.equal(await pointUnchanged(before, before, 2093, 490, true), true)
  assert.equal(await pointUnchanged(before, after, 2093, 490, true), false)
  assert.equal(await pointUnchanged(blank, blank, 2093, 490, true), false)
})

test('10617 reads from bottom to top with overlap, saves baseline and folds picker', async () => {
  const f = lists([picker(), trigger(false), lastPage, firstPage, trigger(true), listChecked, assertion], { moves: ['up'] })
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.scrolls, ['down', 'down', 'up', 'up', 'up'])
  assert.deepEqual(f.taps, ['支架15', '支架15'])
  const context = JSON.parse(f.prompts[0].split('\n').at(-1))
  assert.equal(context.test_data, f.task.test_data)
  assert.deepEqual(context.goal.absent, ['夹具03'])
  assert.equal(f.events.filter(e => e.step.includes('读取列表')).length, 2)
  assert.deepEqual(JSON.parse(f.prompts.at(-1).split('\n').at(-1)).listEvidence.before.items, all.items)
  assert.equal(f.acts.length, 1)
})

test('10618 verifies both ends despite a false single-page claim and a clipped current value', async () => {
  const f = lists([picker(), trigger(false), page(lastPage.items), page(firstPage.items),
    trigger(true), listChecked, assertion], { target: '夹具04', moves: ['up'] })
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.scrolls, ['down', 'down', 'up', 'up', 'up'])
  assert.deepEqual(JSON.parse(f.prompts.at(-1).split('\n').at(-1)).listEvidence.before.items, all.items)
})

test('a stalled return trip cannot discard earlier rows even when a single page is reported', async () => {
  const f = lists([picker(), trigger(true), page(['夹具04', '支架15'], false, false), page(firstPage.items),
    trigger(true)], { moves: ['down'] })
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.match(result.actual, /往返滚动/)
  assert.equal(f.acts.length, 0)
})

test('10618 closes only an expanded menu, reads a fresh list, never creates a duplicate', async () => {
  const f = lists([picker('工件库管理', 'collapse'), reset, picker(), trigger(false),
    page(['支架15', '夹具04']), trigger(true)], { target: '夹具04' })
  f.env.checkAndroidApp = async () => {}
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /已存在「夹具04」/)
  assert.deepEqual(f.taps, ['工件库管理', '支架15', '支架15'])
  assert.equal(f.acts.length, 0)
})

const history = '1、操作员已在“搜索传感器”中选中测试设备并点击“连接传感器”。'
const ip = '192.0.2.1'
function connectedCase(replies) {
  const f = lists(replies, { select: true })
  f.task.preconditions = history + '顶部显示已连接，激光关闭。\n2、右侧当前库为“基准库A”，含 JOB 1。'
  f.task.skills.unshift({ kind: 'overview', body: '应用概览', rules: { reuse_sensor_ip: ip } })
  f.env.readPeers = async () => [ip]
  return f
}

test('10653 verifies current sensor state, keeps remaining checks and preserves the source case', async () => {
  const f = connectedCase([{ status: '已连接' }, picker(), trigger(false), all, option, rechecked('基准库A'), assertion])
  const original = structuredClone(f.task)
  assert.equal((await f.run()).passed, true)
  assert.equal(f.events[0].step, '前置条件 · 核对目标传感器')
  assert.deepEqual(JSON.parse(f.prompts[1].split('\n').at(-1)).rules.map(rule => rule.text),
    ['顶部显示已连接，激光关闭。', '2、右侧当前库为“基准库A”，含 JOB 1。'])
  assert.deepEqual(f.taps, ['支架15', '基准库A'])
  assert.match(f.acts[0], /无需重复连接/)
  assert.ok(!f.acts[0].includes(history))
  assert.deepEqual(f.task, original)
})

test('a sensor mismatch, missing IP or unclear status blocks preparation before any input', async () => {
  for (const [status, peers, outcome] of [
    ['断开', [], 'blocked'], ['断开', [ip], 'uncertain'], ['已连接', ['192.0.2.2'], 'uncertain'],
    ['已连接', [ip, '192.0.2.2'], 'uncertain'], ['无法确认', [ip], 'uncertain'], [null, [ip], 'uncertain'],
  ]) {
    const f = connectedCase([{ status }])
    if (!status) delete f.task.skills[0].rules.reuse_sensor_ip
    f.env.readPeers = async () => peers
    assert.equal((await f.run()).outcome, outcome)
    assert.equal(f.events.at(-1).rule_issues[0].quote, history)
    assert.deepEqual(f.taps, [])
    assert.deepEqual(f.acts, [])
  }
})

test('connection tests, formal connection actions and conflicting IPs do not qualify for reuse', () => {
  const { task } = connectedCase([])
  for (const step of ['断开传感器', '连接目标传感器', '点击重新连接', '查看连接记录']) {
    assert.equal(sensorRequirement(task, [step]), undefined)
  }
  assert.equal(sensorRequirement({ ...task, title: '验证传感器连接' }, task.actions), undefined)
  assert.equal(sensorRequirement({ ...task, preconditions: history + '必须保留操作记录。' }, task.actions), undefined)
  assert.ok(sensorRequirement({ ...task, test_data: '设备 192.0.2.2' }, task.actions).error)
})

test('loss of the verified connection prevents selection and the start of formal steps', async () => {
  for (const lostAt of [2, 3]) {
    const f = connectedCase([{ status: '已连接' }, picker(), trigger(false), all, option,
      lostAt === 2 ? trigger(true) : rechecked('基准库A')])
    let reads = 0
    f.env.readPeers = async () => ++reads < lostAt ? [ip] : []
    const result = await f.run()
    assert.equal(result.outcome, 'uncertain')
    assert.match(result.actual, /目标传感器/)
    assert.deepEqual(f.taps, ['支架15', lostAt === 2 ? '支架15' : '基准库A'])
    assert.deepEqual(f.acts, [])
  }
})

test('10653 resolves the new name, selects an exact record, checks JOB, compares the final list', async () => {
  const data = 'ABCD12345678901234567'
  const more = [rule(3, 'uncertain'), rule(4, 'uncertain')]
  const start = picker()
  start.checks.push(...more)
  const end = rechecked('基准库A')
  const f = lists([start, trigger(false), firstPage, lastPage, option, end, { ...all, current: '基准库A' }, assertion],
    { select: true, target: data, moves: ['down'] })
  f.task.preconditions += '已记录原库名清单和总数 N。\n3、本次新名称在列表中不存在。'
  f.task.expected = '列表仍为原来的 N 项，只有“基准库A”标为“当前”。'
  f.task.assertions = [f.task.expected]
  f.task.policy.verification = 'step'
  assert.deepEqual(listGoal(f.task), { mode: 'select', selected: '基准库A', absent: [data], record: true })
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['支架15', '基准库A'])
  assert.deepEqual(f.scrolls.slice(0, 5), ['up', 'up', 'down', 'down', 'down'])
  const { listEvidence } = JSON.parse(f.prompts.at(-1).split('\n').at(-1))
  assert.equal(listEvidence.before.count, 3)
  assert.equal(listEvidence.after.current, '基准库A')
  assert.equal(f.events.some(e => e.step.includes('清单对比')), true)
})

test('incomplete, stalled or non-contiguous pages cannot prove absence, even if the model passes', async () => {
  for (const other of [firstPage, page(['隔页', '末尾'], false, true), { ...lastPage, clear: false }]) {
    const f = lists([{ ...rechecked(), picker: picker().picker }, trigger(true), firstPage, other,
      ...(other === firstPage ? [{ ...firstPage, clear: false }] : []), trigger(true)],
      { moves: ['down'] })
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.equal(f.acts.length, 0)
    assert.deepEqual(f.taps, ['支架15'])
  }
  assert.throws(() => joinPages(['a', 'b'], ['b', 'a']))
  const f = lists([rechecked()])
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.equal(f.taps.length, 0)
})

test('list selection requires policy, an exact existing name and independent confirmation', async () => {
  for (const [mode, pages, outcome] of [
    ['read', [all], 'blocked'], ['select', [page(['支架15', '基准库AB'])], 'blocked'],
    ['select', [all, { ...option, value: '基准库AB' }], 'uncertain'],
    ['select', [all, { ...option, safe: false }], 'uncertain'],
  ]) {
    const f = lists([picker(), trigger(true), ...pages, trigger(true)], { mode, select: true })
    assert.equal((await f.run()).outcome, outcome)
    assert.deepEqual(f.taps, ['支架15'])
    assert.equal(f.acts.length, 0)
  }
  const f = lists([picker(), trigger(true), all, option, rechecked()], { select: true })
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.deepEqual(f.taps, ['基准库A'])
  assert.equal(f.acts.length, 0)
})

test('prohibitions take precedence over picker proposals and selection, no fallback action', async () => {
  const f = lists([picker(), ready, trigger(true), all, missing, trigger(true)], { select: true })
  f.task.policy.forbidden_actions = ['禁止切换记录']
  assert.equal((await f.run()).outcome, 'blocked')
  assert.deepEqual(f.taps, ['支架15'])
  assert.equal(f.acts.length, 0)
  assert.equal(f.events.at(-1).rule_issues[0].field, 'forbidden_actions')
  const wrong = lists([picker(), { ...reset, expanded: false }])
  assert.equal((await wrong.run()).outcome, 'uncertain')
  assert.deepEqual(wrong.taps, [])
})

test('name data or prohibited/ambiguous conditions never authorize selecting a record', () => {
  const { task } = lists([])
  task.preconditions = '本次新名称在列表中不存在。'
  task.test_data = '{"名称":"ABC"}'
  assert.deepEqual(listGoal(task).absent, ['ABC'])
  assert.equal(listGoal(task).selected, undefined)
  task.test_data = '名称：ABC\n工件库名称：XYZ'
  assert.ok(listGoal(task).error)
  task.preconditions = '当前设备为“某设备”。'
  assert.equal(listGoal(task), undefined)
  task.preconditions = '当前库不为“需要排除的库”。'
  assert.equal(listGoal(task), undefined)
  assert.equal(comparisonRule('编辑窗口关闭，仍选中“夹具03”。'), undefined)
  assert.deepEqual(comparisonRule('原有选项仍为 N + 1 项'), { same: false, delta: 1 })
  assert.deepEqual(comparisonRule('列表仍为原来的 N 项'), { same: true, delta: 0 })
})

test('a readiness failure, unrelated condition or exhausted budget prevents opening the picker', async () => {
  const start = { ...picker(), checks: [rule(1, 'violation'), rule(2, 'uncertain')] }
  for (const type of ['readiness', 'unrelated', 'budget']) {
    const f = lists([type === 'budget' ? picker() : start], { select: true })
    if (type === 'readiness') {
      f.task.policy.ready_condition = ['主界面加载完成']
      f.task.preconditions = '当前库为“基准库A”。'
    }
    if (type === 'budget') f.task.policy.preparation.max_actions = 1
    assert.equal((await f.run()).outcome, 'blocked')
    assert.deepEqual(f.taps, [])
  }
})

test('current selection reuses state, duplicate labels do not authorize clicks', async () => {
  const readyCase = lists([{ ...rechecked('基准库A'), picker: picker('基准库A').picker }, assertion], { select: true })
  assert.ok((await readyCase.run()).passed)
  assert.deepEqual(readyCase.taps, [])
  const f = lists([picker(), trigger(true), page(['支架15', '基准库A', '基准库A']), trigger(true)], { select: true })
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.deepEqual(f.taps, ['支架15'])
})

test('UIA supplies fresh points but cannot replace the option verification, even on reverse lookup', async () => {
  const f = lists([picker(), trigger(false), lastPage, firstPage, lastPage, option, rechecked('基准库A'), assertion],
    { select: true, moves: ['up', 'down'] })
  const label = value => createHash('sha256').update(value).digest('hex')
  const rect = { enabled: true, x: 68, y: 25, w: 100, h: 40 }
  f.env.device.controls = async () => [
    { ...rect, role: 'Button', label: label('当前工件库下拉框') },
    { ...rect, role: 'ListItem', label: label('基准库A') },
  ]
  const locations = []
  f.agent.aiLocate = async prompt => { locations.push(prompt); return { center: [100, 45] } }
  assert.equal((await f.run()).passed, true)
  assert.equal(locations.length, 1)
  assert.deepEqual(f.scrolls, ['down', 'down', 'up', 'up', 'up', 'down'])
  assert.ok(f.prompts.some(prompt => prompt.includes('kind="option"')))
})

test('postcondition catches renamed entries even if the count remains N', async () => {
  const f = lists([picker(), trigger(true), all, trigger(true), listChecked, page(['支架15', '新项', '基准库A'])])
  f.task.expected = '列表仍为原来的 N 项'
  const result = await f.run()
  assert.equal(result.outcome, 'failed')
  assert.match(result.actual, /新增 新项，减少 夹具01/)
})

test('manual cancellation interrupts scrolling and prevents even a cleanup tap', async () => {
  const f = lists([picker(), trigger(true), firstPage])
  f.env.device.actionSpace = () => [{ name: 'Scroll', call: async () => f.controller.abort(new Error('人工停止')) }]
  await assert.rejects(f.run, /人工停止/)
  assert.deepEqual(f.taps, [])
  assert.deepEqual(f.acts, [])
})

test('manual stop during Android preparation cannot be mistaken for blocking', async () => {
  const f = fixture([missing, safe])
  f.env.checkAndroidApp = async () => {}
  f.agent.aiLocate = async () => {
    f.controller.abort(new Error('人工停止'))
    return { center: [100, 45] }
  }
  await assert.rejects(f.run, /人工停止/)
  assert.equal(f.taps.length, 0)
  assert.equal(f.acts.length, 0)
})

test('an unclear but safely located list can be read again in place before any scroll', async () => {
  const f = lists([picker(), trigger(false), { ...all, clear: false }, all, trigger(true), listChecked, assertion])
  Object.assign(f.task.policy.preparation, planned)
  assert.equal((await f.run()).passed, true)
  assert.deepEqual(f.taps, ['支架15', '支架15'])
  assert.equal(f.events.filter(e => e.step.includes('列表重试')).length, 1)
})

test('a timed out observation ends preparation for this case without invoking formal steps', async () => {
  const f = fixture([ready, assertion], planned)
  const previous = f.agent.createInsight
  f.agent.createInsight = () => ({ aiQuery: async () => { throw new Error('前置准备视觉模型请求超时') } })
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.equal(f.acts.length, 0)
  f.agent.createInsight = previous
  assert.equal((await f.run()).passed, true)
  assert.equal(f.acts.length, 1)
})

test('timeout aborts the model request and releases the per-case budget', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const f = fixture([], { timeout_seconds: 10 })
  const signals = []
  f.env.onPreparation = signal => signals.push(signal)
  f.agent.createInsight = () => ({ aiQuery: async () => {
    t.mock.timers.tick(10001)
    return missing
  } })
  const result = await f.run()
  assert.equal(result.outcome, 'blocked')
  assert.match(result.actual, /超时/)
  assert.equal(signals[0].aborted, true)
  assert.equal(signals.at(-1), undefined)
  assert.equal(f.taps.length, 0)
  assert.equal(f.acts.length, 0)
})

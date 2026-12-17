import assert from 'node:assert/strict'
import test from 'node:test'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { applySkillContext, taskCases } from './skill-context.mjs'

const jpeg = await sharp({ create: { width: 120, height: 80, channels: 3, background: 'white' } }).jpeg().toBuffer()

async function delayedForm({ unsafe = false, stuck = false, deny = false } = {}) {
  const dialog = await sharp(Buffer.from('<svg width="120" height="80"><rect width="120" height="80" fill="#369"/><rect x="20" y="20" width="80" height="40" fill="white"/></svg>')).jpeg().toBuffer()
  const controller = new AbortController(), events = [], clicks = []
  let current = jpeg
  const device = {
    screenshotBase64: async () => 'data:image/jpeg;base64,' + current.toString('base64'),
    actionSpace: () => [{ name: 'Tap', async call({ locate }) {
      clicks.push(locate.description)
      if (!stuck) current = jpeg
    } }],
  }
  const agent = {
    setAIContext() {},
    async aiAct() { clicks.push('新建'); current = dialog },
    async aiLocate() { return { center: [80, 50] } },
    async aiQuery(prompt) {
      const { steps } = JSON.parse(prompt.split('\n').at(-1))
      const forbidden = deny && steps[0].text.includes('取消')
      return { checks: [{ id: 1, status: forbidden ? 'violation' : 'pass', reason: forbidden ? '禁止取消' : '' }] }
    },
    createInsight: () => ({ aiQuery: async prompt => {
      if (prompt.startsWith('用例失败后')) return { status: unsafe ? 'blocked' : 'cancel', title: '新建工件库' }
      if (prompt.startsWith('复核弹窗')) return { closed: current === jpeg, clear: current === jpeg }
      if (prompt.includes('红圈')) return { exact: true, safe: true, inModule: true, clean: true, title: '新建工件库' }
      return { checks: [{ id: 1, status: 'fail', frames: [1], actual: '未出现所需字段' }] }
    } }),
  }
  const item = { actions: ['点击“新增工件库”'], expected: '“新建工件库”窗口打开', skills: [],
    policy: { verification: 'step', failure_recovery: 'cancel_empty', forbidden_actions: ['不得改变已有数据'] } }
  item.assertions = [item.expected]
  const run = () => executeDesktopCase(agent, '客户端', item, row => events.push(row), controller.signal,
    { device, capture: async () => current, checkWindow: async () => {} })
  return { clicks, events, dialog, run, controller, agent, device, item }
}

test('without explicit Skill permission an empty dialog is preserved after failure', async () => {
  const f = await delayedForm()
  delete f.item.policy.failure_recovery
  assert.equal((await f.run()).unsettled, true)
  assert.deepEqual(f.clicks, ['新建'])
  assert.match(f.events.at(-1).actual, /未授权/)
})

test('a failed explicit Cancel is never clicked again by recovery', async () => {
  const f = await delayedForm()
  f.item.actions[0] = '点击窗口内的“取消”。'
  f.item.expected = f.item.assertions[0] = '窗口关闭'
  assert.ok((await f.run()).unsettled)
  assert.equal(f.clicks.length, 1)
})

test('a form changed during the cleanup checks remains untouched', async () => {
  const f = await delayedForm()
  const fresh = await sharp(f.dialog).composite([{ input: { create: { width: 35, height: 10, channels: 3,
    background: '#222' } }, left: 40, top: 25 }]).jpeg().toBuffer()
  const locate = f.agent.aiLocate
  f.agent.aiLocate = async () => {
    f.device.screenshotBase64 = async () => fresh.toString('base64')
    return locate()
  }
  const result = await f.run()
  assert.ok(result.unsettled)
  assert.deepEqual(f.clicks, ['新建'])
})

test('a menu that remains closed for the first three samples is not asserted prematurely', async () => {
  const f = await delayedForm()
  f.item.actions[0] = '点击管理'
  f.item.expected = f.item.assertions[0] = '操作菜单已展开'
  let reads = 0
  const agent = { ...f.agent, createInsight: get => ({ aiQuery: async () => {
    assert.ok(get().screenshot.base64.endsWith(f.dialog.toString('base64')))
    return { checks: [{ id: 1, status: 'pass', actual: '菜单打开', frames: [1] }] }
  } }) }
  const result = await executeDesktopCase(agent, '客户端', f.item, () => {}, f.controller.signal, {
    device: f.device, checkWindow: async () => {}, capture: async () => ++reads <= 4 ? jpeg : f.dialog,
  })
  assert.equal(result.passed, true)
  assert.equal(f.clicks.length, 1)
})

test('failed case retains original evidence and cancels its own empty dialog once before continuing', async () => {
  const f = await delayedForm()
  const result = await f.run()
  assert.equal(result.outcome, 'failed')
  assert.equal(result.screenshot, f.dialog)
  assert.deepEqual(f.clicks, ['新建', '取消'])
  assert.equal(f.events.at(-1).step, '清理残留弹窗')
  assert.equal(f.events.at(-1).screenshot, jpeg)
  assert.equal(f.events.at(-1).outcome, 'passed')
  assert.ok(!result.unsettled)
})

test('unowned, unsafe or skill-blocked dialogs are left untouched, and a stuck cancel is never retried', async () => {
  for (const config of [{ unsafe: true }, { deny: true }, { stuck: true }]) {
    const f = await delayedForm(config)
    const result = await f.run()
    assert.equal(result.outcome, 'failed')
    assert.equal(result.unsettled, true)
    assert.deepEqual(f.clicks, config.stuck ? ['新建', '取消'] : ['新建'])
    assert.equal(f.events.at(-1).outcome, 'uncertain')
  }
})

test('a manual stop during settling prevents both an assertion and a cleanup click', async () => {
  const f = await delayedForm()
  const act = f.agent.aiAct
  f.agent.aiAct = async () => {
    await act()
    setTimeout(() => f.controller.abort(new Error('手动停止')), 50)
  }
  f.agent.createInsight = assert.fail
  await assert.rejects(f.run(), /手动停止/)
  assert.deepEqual(f.clicks, ['新建'])
})

test('a missing dialog exhausts the wait and is judged once on the latest screenshot without resubmitting', async () => {
  const f = await delayedForm()
  let assertions = 0
  f.agent.aiAct = async () => { f.clicks.push('新建') }
  f.agent.createInsight = () => ({ aiQuery: async prompt => {
    if (prompt.startsWith('用例失败后')) return { status: 'none' }
    assertions++
    return { checks: [{ id: 1, status: 'fail', frames: [1], actual: '窗口未打开' }] }
  } })
  const start = performance.now()
  const result = await f.run()
  assert.ok(performance.now() - start >= 4900)
  assert.equal(result.outcome, 'failed')
  assert.equal(result.screenshot, jpeg)
  assert.equal(assertions, 1)
  assert.match(result.actual, /等待.*超时/)
  assert.deepEqual(f.clicks, ['新建'])
})

function sensorFixture(states, peers, verification = 'final') {
  const ip = '192.0.2.1'
  const actions = ['启动软件', '搜索传感器', '点击连接传感器', '检查工件库']
  const data = {
    skills: [], actions, preconditions: '传感器已连接', test_data: '', expected: '工件库已加载',
    assertions: ['启动完成', '传感器准备就绪', '连接正常', '工件库已加载'],
    policy: { verification, sensor_setup: { ip, first: 2, last: 3 } },
  }
  const clicks = [], events = [], evidence = []
  const agent = {
    setAIContext() {},
    async aiBoolean() { return true },
    async aiAct(prompt) { clicks.push(prompt.split('当前操作：').at(-1)) },
    createInsight() {
      return { async aiQuery(prompt) {
        if (prompt.startsWith('只读本次截图')) return { status: states.shift() }
        const { frames } = JSON.parse(prompt.split('\n').at(-1))
        evidence.push(frames)
        return { checks: [{ id: 1, status: 'pass', frames: [1], actual: '已核对' }] }
      } }
    },
  }
  const run = () => executeDesktopCase(agent, '客户端', data, e => events.push(e),
    new AbortController().signal, { capture: async () => jpeg, readPeers: async () => peers.shift() })
  return { run, clicks, events, evidence, data }
}

test('a second case reuses only a freshly verified connection and retains numbered evidence', async () => {
  const ip = '192.0.2.1'
  const f = sensorFixture(['断开', '已连接', '已连接'], [[], [ip], [ip]])
  assert.ok((await f.run()).passed)
  assert.ok((await f.run()).passed)
  assert.deepEqual(f.clicks, [...f.data.actions, '启动软件', '检查工件库'])
  assert.deepEqual(f.evidence[1].map(frame => frame.step), [1, 2, 3, 4])
  assert.match(f.evidence[1][1].action, /未执行/)
  assert.equal(f.events.filter(e => /复用当前连接/.test(e.actual) && e.screenshot === jpeg).length, 3)
})

test('step assertions still run on reused evidence, explicit tests without setup always run', async () => {
  const f = sensorFixture(['已连接'], [['192.0.2.1']], 'step')
  assert.ok((await f.run()).passed)
  assert.equal(f.evidence.length, 4)
  delete f.data.policy.sensor_setup
  assert.ok((await f.run()).passed)
  assert.deepEqual(f.clicks, ['启动软件', '检查工件库', ...f.data.actions])
})

test('unknown, conflicting or incorrect peers and failed post-connection checks stop before business input', async () => {
  for (const [state, peers] of [['无法确认', []], ['断开', ['192.0.2.1']], ['已连接', []],
    ['已连接', ['192.0.2.2']], ['已连接', ['192.0.2.1', '192.0.2.2']]]) {
    const f = sensorFixture([state], [peers])
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.deepEqual(f.clicks, ['启动软件'])
    assert.equal(f.events.at(-1).screenshot, jpeg)
  }
  const f = sensorFixture(['断开', '已连接'], [[], ['192.0.2.2']])
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.deepEqual(f.clicks, f.data.actions.slice(0, 3))
})

function fixture(checks) {
  const actions = []
  const events = []
  const agent = {
    setAIContext(key, text) {
      assert.equal(key, 'default')
      assert.ok(text.indexOf('应用说明') < text.indexOf('模块说明'))
    },
    async aiBoolean(prompt) {
      assert.ok(checks.length, `出现未预期的检查 ${prompt}`)
      return checks.shift()
    },
    async aiQuery(prompt) {
      const { rules } = JSON.parse(prompt.split('\n').at(-1))
      const answer = await this.aiBoolean(prompt)
      if (typeof answer !== 'boolean') return answer
      return { checks: rules.map(({ id }) => ({ id, status: answer ? 'pass' : 'violation', reason: answer ? '' : '状态不一致' })) }
    },
    async aiAct(prompt) { actions.push(prompt) },
    createInsight(context) {
      return { aiQuery: async prompt => {
        const { expectations } = JSON.parse(prompt.split('\n').at(-1))
        const answer = await this.aiBoolean(prompt)
        if (typeof answer !== 'boolean') return answer
        return { checks: expectations.map(({ id }) => ({ id, status: answer ? 'pass' : 'fail',
          frames: [context().screenshotSequence.length], actual: '实际界面' })) }
      } }
    },
  }
  const testCase = {
    skills: [{ kind: 'overview', body: '应用说明' }, { kind: 'module', body: '模块说明' }],
    preconditions: '首页', test_data: '测试库', actions: ['打开窗口', '提交名称'],
    assertions: ['窗口已显示', '列表已更新'], expected: '窗口已显示\n列表已更新',
    policy: { verification: 'step', ready_condition: ['首页'], forbidden_actions: ['禁止删除'] },
  }
  const run = () => executeDesktopCase(agent, '测试应用', testCase, e => events.push(e),
    new AbortController().signal, { capture: async () => jpeg })
  return { run, testCase, actions, events, agent }
}

test('two cases in a module share skills, but use fresh inputs, checks and evidence', async () => {
  const { agent, testCase, actions, events } = fixture([...Array(11).fill(true), false])
  const contexts = []
  agent.setAIContext = (key, text) => contexts.push(text)
  const cases = taskCases({
    skill_catalog: [
      { ...testCase.skills[0], id: 2, number: 2 },
      { ...testCase.skills[1], id: 1, number: 3, module: '新建工件库' },
    ],
    cases: [9977, 9976].map(id => ({
      ...testCase, id, module: '新建工件库', skill_refs: [0, 1], preconditions: '前置' + id, test_data: '数据' + id,
    })),
  })
  assert.equal(cases[0].skills[1], cases[1].skills[1])
  const run = c => executeDesktopCase(agent, '测试应用', c, e => events.push(e),
    new AbortController().signal, { capture: async () => jpeg })
  assert.equal((await run(cases[0])).outcome, 'passed')
  assert.equal((await run(cases[1])).outcome, 'failed')
  assert.equal(contexts.length, 1)
  assert.match(contexts[0], /应用说明.*模块说明.*禁止删除/s)
  assert.doesNotMatch(contexts[0], /9977|9976/)
  assert.match(actions[0], /前置9977.*数据9977/s)
  assert.match(actions[2], /前置9976.*数据9976/s)
  assert.equal(events.filter(e => e.step === '技能执行前检查').length, 2)
  assert.equal(events.filter(e => e.step === '技能禁止操作检查').length, 2)
  assert.equal(events.filter(e => e.screenshot === jpeg).length, 4)
})

test('a reused module must still stop on a new rule violation', async () => {
  const { run, agent, actions, testCase } = fixture([...Array(7).fill(true), false])
  let loads = 0
  agent.setAIContext = () => { loads++ }
  assert.ok((await run()).passed)
  testCase.skills = structuredClone(testCase.skills)
  testCase.actions[0] = '删除记录'
  await assert.rejects(run, /技能禁止操作检查未通过/)
  assert.equal(loads, 1)
  assert.equal(actions.length, 2)
})

test('context changes with the active module, revisions, target, or effective restrictions', () => {
  const loaded = []
  const agent = { setAIContext: (key, text) => loaded.push(text) }
  const { testCase } = fixture([])
  testCase.module = '模块一'
  const activate = (a = agent, target = '客户端') => applySkillContext(a, target, false, testCase)
  assert.equal(activate(), '首次加载')
  assert.equal(activate(), '复用')
  testCase.module = '模块二'
  testCase.skills[1].body = '其他模块'
  assert.equal(activate(), '切换模块')
  assert.match(loaded.at(-1), /应用说明.*其他模块/s)
  assert.doesNotMatch(loaded.at(-1), /模块说明/)
  testCase.skills[0].number = 2
  assert.equal(activate(), '更新')
  testCase.skills[1].number = 3
  assert.equal(activate(), '更新')
  testCase.policy.sensor_setup = { ip: '192.0.2.1' }
  assert.equal(activate(), '更新')
  assert.ok(loaded.at(-1).includes('192.0.2.1'))
  testCase.policy.sensor_setup.ip = '192.0.2.2'
  assert.equal(activate(), '更新')
  assert.ok(!loaded.at(-1).includes('192.0.2.1'))
  delete testCase.policy.sensor_setup
  testCase.policy.forbidden_actions = ['禁止覆盖']
  assert.equal(activate(), '更新')
  assert.doesNotMatch(loaded.at(-1), /目标 IP|禁止删除/)
  assert.match(loaded.at(-1), /禁止覆盖/)
  assert.equal(activate({ ...agent }), '首次加载')
  assert.equal(activate(agent, '另一客户端'), '更新')
  assert.match(loaded.at(-1), /另一客户端/)
})

test('platform skill precedes application and module, refreshes on publish and clears on removal', () => {
  const contexts = []
  const agent = { setAIContext: (key, value) => contexts.push(value) }
  const item = taskCases({
    skill_catalog: [
      { id: 1, number: 1, kind: 'platform', body: '自定义规则甲' },
      { id: 2, number: 1, kind: 'overview', body: '应用说明' },
      { id: 3, number: 1, kind: 'module', module: '编辑', body: '模块说明' },
    ],
    cases: [{ module: '编辑', skill_refs: [0, 1, 2], yaml_format: 'midscene-test/v1' }],
  })[0]
  const apply = () => applySkillContext(agent, '测试应用', false, item)
  assert.equal(apply(), '首次加载')
  assert.equal(apply(), '复用')
  assert.match(contexts[0], /【平台执行规则】.*自定义规则甲.*【应用概览】.*应用说明.*【模块技能】.*模块说明/s)
  assert.equal(contexts[0].split('自定义规则甲').length, 2)
  item.skills[0] = { ...item.skills[0], number: 2, body: '自定义规则乙' }
  assert.equal(apply(), '更新')
  assert.match(contexts.at(-1), /自定义规则乙/)
  item.skills.shift()
  assert.equal(apply(), '更新')
  assert.doesNotMatch(contexts.at(-1), /【平台执行规则】|自定义规则|不要为了收尾/)
  assert.match(contexts.at(-1), /测试应用.*应用说明.*模块说明/s)
})

test('legacy snapshots stay usable and broken catalog references cannot reach the agent', () => {
  const { testCase } = fixture([])
  const old = { cases: [testCase] }
  assert.equal(taskCases(old), old.cases)
  const catalog = [{ kind: 'module', module: '模块一', body: '说明' }]
  for (const refs of [[], [-1], [1], ['0'], [0], undefined]) {
    assert.throws(() => taskCases({ skill_catalog: catalog, cases: [{ module: '模块二', skill_refs: refs }] }), /Skill/)
  }
})

test('final verdict uses the reviewed 9 actions and all 7 expectations, preserving an actual mismatch', async () => {
  const { run, actions, events, testCase } = fixture([...Array(11).fill(true), { checks: [
    ...[1, 4, 5, 6, 7].map((frame, i) => ({ id: i + 1, status: 'pass', frames: [frame], actual: '符合' })),
    { id: 6, status: 'fail', frames: [7, 8, 9], actual: '创建成功提示为新库，选中项仍为旧库' },
    { id: 7, status: 'uncertain', frames: [9], actual: '列表未展开' },
  ] }])
  testCase.policy.verification = 'final'
  testCase.actions = ['打开', '搜索', '连接', '检查', '展开菜单', '新建', '记录', '保存', '读回']
  testCase.assertions = []
  testCase.expected = '1、主界面\n2、连接状态<br>3、菜单\n4、弹窗\n5、原值\n6、切换新库\n7、列表'
  const result = await run()
  assert.equal(result.outcome, 'failed')
  assert.match(result.actual, /预期 6.*旧库/)
  assert.match(result.actual, /预期 7.*无法确认/)
  assert.equal(actions.length, 9)
  assert.ok(events.slice(2).every(e => e.screenshot === jpeg))
})

test('incomplete, duplicate, unknown and unsupported verdicts cannot pass or be treated as defects', async () => {
  const good = { id: 1, status: 'pass', frames: [1], actual: '弹窗可见' }
  for (const checks of [[], [good, good], [{ ...good, id: 2 }], [{ ...good, frames: [2] }],
    [{ ...good, status: 'unknown' }], [{ ...good, status: 'uncertain' }], [{ ...good, actual: '' }],
    [{ ...good, status: 'fail', frames: [] }]]) {
    const { run, actions, events } = fixture([true, true, true, { checks }])
    const result = await run()
    assert.equal(result.passed, false)
    assert.equal(result.outcome, 'uncertain')
    assert.equal(events.at(-1).outcome, 'uncertain')
    assert.equal(actions.length, 1)
  }
})

for (const seconds of [undefined, 480]) {
  test(seconds ? 'explicit step deadline interrupts a pending call' : 'default execution has no platform 300s step deadline', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const limit = seconds ?? 300
    const actions = []
    const agent = {
      setAIContext() {},
      async aiBoolean() { return true },
      async aiAct(prompt, { abortSignal }) {
        actions.push(prompt)
        t.mock.timers.tick(limit * 1000 - 1)
        assert.equal(abortSignal.aborted, false)
        if (actions.length === 1) return 'ok'
        t.mock.timers.tick(1)
        // Midscene may rethrow an SDK timeout while a model call is in flight.
        throw new DOMException('model transport timeout', 'TimeoutError')
      },
    }
    const item = { ...fixture([]).testCase, policy: { verification: 'final' } }
    await assert.rejects(executeDesktopCase(agent, '测试应用', item, () => {}, new AbortController().signal,
      { stepTimeoutSeconds: seconds, capture: async () => jpeg }),
      seconds ? { name: 'StepTimeoutError', message: new RegExp(`第 2 步.*超时.*${limit} 秒`) } : { name: 'TimeoutError' })
    assert.equal(actions.length, 2)
  })
}

test('a model deadline before the step limit stays a model error', async () => {
  const agent = {
    setAIContext() {},
    async aiBoolean() { return true },
    async aiAct() { throw new Error('视觉模型单次请求超时（30 秒）') },
  }
  const item = { ...fixture([]).testCase, policy: { verification: 'final' } }
  await assert.rejects(executeDesktopCase(agent, '测试应用', item, () => {}, new AbortController().signal),
    /视觉模型单次请求超时（30 秒）/)
})

test('a case stop during an action blocks verification and all subsequent steps', async () => {
  const controller = new AbortController()
  const actions = []
  const agent = {
    setAIContext() {},
    async aiBoolean() { return true },
    async aiAct(prompt, { abortSignal }) {
      actions.push(prompt)
      controller.abort(new Error('停止当前用例'))
      assert.ok(abortSignal.aborted)
    },
  }
  const item = { ...fixture([]).testCase, policy: { verification: 'step' } }
  await assert.rejects(executeDesktopCase(agent, '测试应用', item, () => assert.fail('unexpected step'),
    controller.signal), /停止当前用例/)
  assert.equal(actions.length, 1)
})

test('Ready condition and forbidden operations are checked before any input', async () => {
  for (const checks of [[false], [true, false]]) {
    const { run, actions } = fixture(checks)
    await assert.rejects(run, /未操作软件/)
    assert.deepEqual(actions, [])
  }
})

test('A failed assertion records the evidence and stops the current case', async () => {
  const { run, actions, events } = fixture([true, true, true, false])
  const result = await run()
  assert.equal(result.passed, false)
  assert.equal(actions.length, 1)
  assert.equal(events.at(-1).outcome, 'failed')
  assert.equal(events.at(-1).expected, '窗口已显示')
})

test('Case preconditions are checked along with the application and module conditions', async () => {
  const { run, testCase, actions, events } = fixture([false])
  testCase.policy.ready_condition = ['应用就绪']
  testCase.policy.check_preconditions = true
  await assert.rejects(run, /未操作软件/)
  assert.equal(events[0].expected, '应用就绪\n首页')
  assert.equal(events[0].rule_issues[1].field, 'preconditions')
  assert.equal(actions.length, 0)
})

test('Final state can fail an otherwise successful case without additional UI actions', async () => {
  const { run, testCase, actions, events } = fixture([true, true, true, true, true, true, false])
  testCase.policy.completion_condition = ['窗口已关闭']
  assert.equal((await run()).passed, false)
  assert.equal(actions.length, 2)
  assert.equal(events.at(-1).step, '技能结束检查')
  assert.equal(events.at(-1).outcome, 'failed')
  assert.equal(events.at(-1).rule_issues[0].field, 'completion_condition')
})

test('rule checks keep each original clause and distinguish conflicts from insufficient evidence', async () => {
  const { run, testCase, actions, events } = fixture([true, { checks: [
    { id: 3, status: 'uncertain', reason: '列表未显示，无法判断名称是否已存在。', step_number: 20 },
    { id: 1, status: 'pass' },
    { id: 2, status: 'violation', reason: '操作要求提交名称。', step_number: 2 },
  ] }])
  testCase.policy.forbidden_actions = ['禁止删除。禁止提交名称。', '禁止使用已有名称']
  await assert.rejects(run, /1 条不符合，1 条无法确认/)
  assert.deepEqual(actions, [])
  assert.equal(events.at(-1).outcome, 'error')
  assert.deepEqual(events.at(-1).rule_issues, [
    { field: 'forbidden_actions', index: 0, quote: '禁止提交名称。', status: 'violation',
      reason: '操作要求提交名称。', step_number: 2 },
    { field: 'forbidden_actions', index: 1, quote: '禁止使用已有名称', status: 'uncertain',
      reason: '列表未显示，无法判断名称是否已存在。', step_number: null },
  ])
})

test('missing, duplicate, invented and ambiguous rule decisions cannot authorize a click', async () => {
  const ok = { id: 1, status: 'pass' }
  for (const checks of [[], [ok], [ok, ok], [ok, { ...ok, id: 3 }], [ok, { id: 2, status: 'unknown' }]]) {
    const { run, testCase, actions, events } = fixture([{ checks }])
    testCase.policy.ready_condition = ['首页。列表就绪。']
    await assert.rejects(run, /无法确认/)
    assert.deepEqual(actions, [])
    assert.ok(events[0].rule_issues.every(issue => issue.status === 'uncertain'))
  }
})

test('a stop during a pending rule check takes priority over the returned verdict', async () => {
  const controller = new AbortController()
  const agent = {
    setAIContext() {},
    async aiQuery(prompt, options) {
      assert.equal(options.abortSignal, controller.signal)
      controller.abort(new Error('已手动停止'))
      return { checks: [{ id: 1, status: 'violation', reason: '已断开' }] }
    },
    async aiAct() { assert.fail('unexpected click') },
  }
  await assert.rejects(executeDesktopCase(agent, '测试应用', fixture([]).testCase,
    () => assert.fail('unexpected issue'), controller.signal), /已手动停止/)
})

test('An older snapshot still checks the final result after all steps', async () => {
  const { run, testCase, actions } = fixture([true, true, true])
  delete testCase.policy
  delete testCase.actions
  testCase.steps = '打开窗口\n提交名称'
  const result = await run()
  assert.equal(result.passed, true)
  assert.equal(result.expected, testCase.expected)
  assert.equal(actions.length, 2)
})

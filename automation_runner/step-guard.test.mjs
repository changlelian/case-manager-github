import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { WindowDevice } from './window-device.mjs'
import { AppDevice } from './android.mjs'
import { replayControl } from './control-locator.mjs'
import { ComputerAgent } from '@midscene/computer'
import { platformModelOptions } from './platform-model.mjs'

const images = await Promise.all(['white', '#356', '#9ba'].map(background => sharp({
  create: { width: 160, height: 90, channels: 3, background },
}).jpeg().toBuffer()))
const signal = new AbortController().signal
const tap = (x, description) => ({ locate: { center: [x, 30], description } })

function fixture(actions, play, names = ['工件库管理', '编辑当前工件库', '取消']) {
  const calls = [], events = [], verified = []
  let screen = 0, step = 0
  const device = new WindowDevice({}, {
    close() {},
    async request(data) {
      if (data.op === 'size') return { width: 160, height: 90 }
      if (data.op === 'capture') return { image: images[screen].toString('base64'), width: 160, height: 90 }
      if (data.op === 'controls') return names.map((name, i) => ({
        role: 'Button', enabled: true, hint: name, label: createHash('sha256').update(name).digest('hex'),
        x: i * 50, y: 20, w: 40, h: 20,
      }))
      calls.push(data.x)
      screen = data.x === 110 ? 0 : data.x === 60 ? 2 : 1
    },
  })
  const agent = {
    setAIContext() {},
    async aiAct(prompt, { abortSignal }) {
      const click = async (x, name) => {
        await device.screenshotBase64()
        return device.actionSpace().find(a => a.name === 'Tap').call(tap(x, name), { signal: abortSignal })
      }
      return play(step++, click, device)
    },
    createInsight: get => ({ aiQuery: async prompt => {
      if (prompt.startsWith('用例失败后')) return { status: 'none' }
      if (!prompt.includes('expectations')) return agent.decide?.(prompt)
      verified.push(get().screenshot.base64)
      return { checks: [{ id: 1, status: 'pass', frames: [1], actual: '已核对' }] }
    } }),
  }
  const item = { skills: [], actions, assertions: actions.map(() => '核对字段'), expected: '核对字段', policy: { verification: 'step' } }
  const options = { checkWindow: async () => device.checkWindow(), device, capture: async () => images[screen] }
  const run = () => executeDesktopCase(agent, '测试应用', item, e => events.push(e), signal, options)
  return { run, item, calls, events, verified, agent, device, options }
}

for (const id of [53, 56, 57]) {
  test('10617 replay #' + id + ' verifies the open dialog before the separate cancel', async () => {
    const f = fixture(['5、在“工件库管理”中选择“编辑当前工件库”，核对备注。', '6、点击编辑窗口的“取消”。'], async (step, click) => {
      if (!step) {
        await click(10, '工件库管理按钮及其下拉箭头')
        await click(60, '编辑当前工件库菜单项')
        if (id !== 56) await click(110, '取消按钮')
      } else await click(110, '编辑工件库对话框底部的取消按钮')
    })
    f.item.assertions = ['备注保留两个空格，计数 5/100', '编辑窗口关闭']
    assert.equal((await f.run()).passed, true)
    assert.deepEqual(f.calls, [10, 60, 110])
    assert.deepEqual(f.verified, [2, 0].map(i => 'data:image/jpeg;base64,' + images[i].toString('base64')))
    if (id !== 56) assert.match(f.events[0].actual, /拦截/)
    assert.equal(f.device.guardAction, undefined)
  })
}

test('a mismatched live target blocks the case, even if the description claims the right control', async () => {
  const f = fixture(['点击“预览”', '点击“删除”'], (_, click) => click(60, '预览'), ['预览', '删除'])
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.equal(result.unsettled, true)
  assert.deepEqual(f.calls, [])
  assert.equal(f.events[0].screenshot, images[0])
  assert.match(f.events[0].actual, /删除|不符/)
  assert.equal(f.verified.length, 0)
})

test('duplicate submit is never dispatched and a swallowed SDK error cannot reopen the step', async () => {
  const f = fixture(['点击“提交”'], async (_, click) => {
    await click(10, '提交')
    await click(10, '提交').catch(() => {})
    await click(60, '删除').catch(() => {})
  }, ['提交', '删除'])
  await f.run()
  assert.deepEqual(f.calls, [10])
  assert.match(f.events[0].actual, /拦截/)
})

test('a free-form step cannot perform unauthorized cancel, confirmation or destructive actions', async () => {
  for (const name of ['取消', '删除', '提交', '关闭']) {
    const f = fixture(['查看商品详情，不要点击“' + name + '”'], (_, click) => click(10, name), [name])
    f.agent.decide = () => ({ decision: 'allow', exact: true, target: name, quote: name })
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.deepEqual(f.calls, [])
  }
})

test('an unrelated input target and a repeated confirmation cannot be used to bypass a submit rule', async () => {
  const f = fixture(['填写名称后点击保存'], async (_, click, device) => {
    await click(10, '保存')
    await device.actionSpace().find(a => a.name === 'KeyboardPress').call({ keyName: 'Enter' })
  }, ['保存'])
  f.agent.decide = () => ({ decision: 'allow', exact: true, target: '保存', quote: '保存' })
  assert.equal((await f.run()).outcome, 'uncertain')
  assert.deepEqual(f.calls, [10])
  const g = fixture(['在名称输入框中输入“演示”'], async (_, click, device) => {
    await device.screenshotBase64()
    await device.actionSpace().find(a => a.name === 'Input').call({ ...tap(10, '名称'), value: '演示' })
  }, ['提交'])
  g.agent.decide = () => ({ decision: 'allow', exact: true, target: '名称', quote: '名称' })
  assert.equal((await g.run()).outcome, 'uncertain')
  assert.deepEqual(g.calls, [])
})

test('the guard never reuses an authorization after a gesture was interrupted during review', async () => {
  const f = fixture(['选择个人设置'], (_, click) => click(10, '设置'), [])
  const controller = new AbortController()
  f.agent.decide = () => {
    controller.abort(new Error('人工停止'))
    return { decision: 'allow', exact: true, target: '设置', quote: '设置' }
  }
  await assert.rejects(executeDesktopCase(f.agent, '应用', f.item, assert.fail, controller.signal, f.options), /人工停止/)
  assert.deepEqual(f.calls, [])
})

test('an uncertain visual decision retries only the screenshot and preserves the scene', async () => {
  const f = fixture(['进入个人中心修改头像'], (_, click) => click(10, '个人中心'), [])
  let attempts = 0
  f.agent.decide = () => { attempts++; return { decision: 'uncertain' } }
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.equal(attempts, 2)
  assert.deepEqual(f.calls, [])
  assert.equal(f.events.length, 1)
  assert.match(f.events[0].actual, /无法确认/)
})

test('Android checks permission before sending to the phone', async () => {
  const device = new AppDevice('emulator-5554')
  device.guardAction = async () => { throw new Error('未授权') }
  device.guardApp = async () => { throw new Error('不应调用真实设备') }
  await assert.rejects(device.actionSpace().find(a => a.name === 'Tap').call(tap(10, '提交')), /未授权/)
})

test('control replay checks the guard before dispatching a cached native action', async () => {
  const f = fixture([], () => {}, ['预览'])
  const [row] = await f.device.controls()
  f.device.guardAction = async () => { throw new Error('未授权') }
  await assert.rejects(replayControl({ kind: 'tap', name: '预览' },
    { control: { role: 'Button', label: row.label }, state: { role: 'Edit', id: 'other' } },
    f.device, signal), /未授权/)
  assert.deepEqual(f.calls, [])
})

test('a large custom UI allows only a fresh, grounded target and stops when the target appears', async () => {
  const f = fixture(['进入个人中心查看头像'], async (_, click) => {
    await click(10, '个人中心')
    await click(60, '其他')
  }, [])
  const big = await sharp(images[0]).resize(1920, 1080).jpeg().toBuffer()
  f.device.screenshotBase64 = async () => {
    f.device.dimensions = { width: 1920, height: 1080 }
    return 'data:image/jpeg;base64,' + big.toString('base64')
  }
  f.agent.decide = () => f.calls.length ? { decision: 'reached' } :
    { decision: 'allow', target: '个人中心', quote: '进入个人中心', exact: true }
  assert.ok((await f.run()).passed)
  assert.deepEqual(f.calls, [10])
  assert.match(f.events[0].actual, /拦截/)
})

test('a conflicting label or a changed target after visual review must not dispatch', async () => {
  for (const changed of [false, true]) {
    const f = fixture(['点击“分享”'], (_, click) => click(10, '分享'), [])
    f.agent.decide = () => {
      if (changed) f.device.screenshotBase64 = async () => images[1].toString('base64')
      return { decision: 'allow', target: changed ? '分享' : '删除', quote: '分享', exact: true }
    }
    assert.equal((await f.run()).outcome, 'uncertain')
    assert.deepEqual(f.calls, [])
  }
})

test('an uncertain step assertion gets one read-only retry with fresh evidence', async () => {
  const f = fixture(['点击“详情”'], (_, click) => click(10, '详情'), ['详情'])
  let checks = 0
  f.agent.createInsight = () => ({ aiQuery: async () => ({
    checks: [{ id: 1, status: ++checks === 1 ? 'uncertain' : 'pass', frames: [1], actual: '已显示' }],
  }) })
  const result = await f.run()
  assert.equal(result.passed, true)
  assert.deepEqual(f.calls, [10])
  assert.equal(checks, 2)
  assert.match(f.events[0].actual, /重新截图/)
})

test('an execution error is recorded against its own step with evidence', async () => {
  const f = fixture(['点击“设置”'], () => { throw new Error('定位失败') })
  const result = await f.run()
  assert.equal(result.outcome, 'error')
  assert.equal(f.events[0].screenshot, images[0])
  assert.match(f.events[0].step, /步骤 1/)
})

test('an explicit menu path is dispatched as individual Midscene taps without free planning', async () => {
  const f = fixture(['在“项目管理”中选择“编辑项目”，核对名称。'], () => assert.fail('unexpected planning'), ['项目管理', '编辑项目'])
  const sent = []
  f.agent.callActionInActionSpace = async (name, args, abortSignal) => {
    assert.equal(name, 'Tap')
    assert.equal(abortSignal.aborted, false)
    const target = args.locate.prompt
    sent.push(target)
    await f.device.screenshotBase64()
    await f.device.actionSpace().find(a => a.name === name).call(tap(sent.length === 1 ? 10 : 60, target))
  }
  assert.ok((await f.run()).passed)
  assert.deepEqual(sent, ['项目管理', '编辑项目'])
  assert.deepEqual(f.calls, [10, 60])
})

test('a missing locator retries once, but an already dispatched tap is never repeated', async () => {
  for (const dispatched of [false, true]) {
    const f = fixture(['点击“详情”'], () => assert.fail('unexpected planning'), ['详情'])
    let attempts = 0
    f.agent.callActionInActionSpace = async () => {
      attempts++
      if (dispatched || attempts > 1) {
        await f.device.screenshotBase64()
        await f.device.actionSpace().find(a => a.name === 'Tap').call(tap(10, '详情'))
      }
      if (attempts === 1) throw new Error('Element not found: 详情')
    }
    const result = await f.run()
    assert.equal(attempts, dispatched ? 1 : 2)
    assert.equal(result.passed, !dispatched)
    assert.deepEqual(f.calls, [10])
  }
})

test('SDK literal route locates and verifies one tap, with no planning or extra action', async () => {
  const f = fixture(['点击“预览”'], () => assert.fail('unexpected planning'), [])
  const replies = [
    '{"bbox_2d":[20,200,100,460]}',
    '<data-json>{"decision":"allow","target":"预览","quote":"预览","exact":true}</data-json>',
    '<data-json>{"checks":[{"id":1,"status":"pass","frames":[1],"actual":"详情可见"}]}</data-json>',
  ]
  const agent = new ComputerAgent(f.device, {
    generateReport: false,
    ...platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 10 }, async () => ({
      choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }],
    })),
  })
  try {
    const result = await executeDesktopCase(agent, '测试应用', f.item, e => f.events.push(e), signal, f.options)
    assert.ok(result.passed, result.actual)
    assert.deepEqual(f.calls, [10])
    assert.equal(agent.dump.executions.flatMap(e => e.tasks).filter(t => t.subType === 'Plan').length, 0)
  } finally { await agent.destroy() }
})

test('the installed Midscene SDK can nest a read-only decision during a real device action', async () => {
  const f = fixture(['进入个人中心查看头像'], assert.fail, [])
  const responses = [
    '<planning>click</planning><log>click</log><action-type>Tap</action-type>' +
      '<action-param-json>{"locate":{"prompt":"个人中心","bbox_2d":[20,200,100,460]}}</action-param-json>',
    '<data-json>{"decision":"allow","target":"个人中心","quote":"进入个人中心","exact":true}</data-json>',
    '<planning>done</planning><complete success="true">ok</complete>',
    '<data-json>{"checks":[{"id":1,"status":"pass","frames":[1],"actual":"头像可见"}]}</data-json>',
  ]
  const agent = new ComputerAgent(f.device, {
    generateReport: false,
    ...platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 10 }, async () => ({
      choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: responses.shift() } }],
    })),
  })
  try {
    const result = await executeDesktopCase(agent, '测试应用', f.item, e => f.events.push(e), signal, f.options)
    assert.ok(result.passed, result.actual)
    assert.equal(responses.length, 0)
    assert.equal(f.calls.length, 1)
    assert.equal(agent.dump.executions.flatMap(e => e.tasks).filter(t => t.subType === 'Tap').length, 1)
  } finally { await agent.destroy() }
})

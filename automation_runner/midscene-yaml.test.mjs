import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import test from 'node:test'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { ElementFlow } from './element-flow.mjs'

const image = await sharp({ create: { width: 100, height: 60, channels: 3, background: 'white' } }).jpeg().toBuffer()
const tasks = [
  { name: '前置条件', flow: [{ aiAssert: '当前已连接' }] },
  { name: '步骤 1 · 点击“设置”，选择“参数”', flow: [{ aiTap: '设置' }, { aiTap: '参数' }, { aiAssert: '表单可见' }] },
  { name: '步骤 2 · 填写资料', flow: [{ aiInput: '编号', value: '0010' }, { aiInput: '备注', value: '测试' }, { aiAssert: '已填写' }] },
  { name: '步骤 3 · 根据页面提示选择栏目', flow: [{ aiAct: '根据页面提示选择栏目' }, { aiAssert: '栏目已选' }] },
]
const digest = text => createHash('sha256').update(text).digest('hex')
function sample({ alter, ready = true, failAt, noAck, android = false, reuse = false } = {}) {
  const doc = { [android ? 'android' : 'computer']: {}, tasks: structuredClone(tasks) }
  alter?.(doc)
  const script = JSON.stringify(doc)
  const item = { id: 1234, module: '示例', preconditions: '当前已连接', test_data: '', skills: [],
    policy: { check_preconditions: true, verification: 'step' },
    actions: tasks.slice(1).map(t => t.name.split(' · ')[1]),
    assertions: ['表单可见', '已填写', '栏目已选'], expected: '表单可见\n已填写\n栏目已选',
    midscene_yaml: script, yaml_sha256: digest(script) }
  const calls = [], events = []
  const device = { guardsActions: true, screenshotBase64: async () => 'data:image/jpeg;base64,' + image.toString('base64') }
  const agent = {
    setAIContext() { calls.push('skill') },
    aiQuery: async () => {
      calls.push('前置检查')
      return { checks: [{ id: 1, status: ready ? 'pass' : 'violation', reason: ready ? '' : '当前状态' }] }
    },
    async callActionInActionSpace(type, args) {
      const name = args.locate.prompt
      if (name === noAck) return
      const sent = await device.guardAction(type, { ...args, locate: { description: name, center: [50, 28] } })
      calls.push([type, name, args.value].filter(Boolean).join('/'))
      sent()
      if (name === failAt) throw new Error('输入失败')
    },
    aiAct: async prompt => { calls.push(prompt.split('当前操作：').at(-1)) },
    createInsight: () => ({ aiQuery: async prompt => {
      const { proposed, expectations } = JSON.parse(prompt.split('\n').at(-1))
      if (proposed) return { decision: 'allow', exact: true, quote: proposed.type === 'Input' ? '填写' : proposed.target,
        target: proposed.target }
      const actual = expectations[0].text
      calls.push('核对/' + actual)
      return { checks: [{ id: 1, status: actual === failAt ? 'fail' : 'pass', frames: [1], actual }] }
    } }),
  }
  const run = () => executeDesktopCase(agent, '实例', item, e => events.push(e), new AbortController().signal, {
    device, capture: async () => image, [android ? 'checkAndroidApp' : 'checkWindow']: async () => {},
    flow: reuse ? new ElementFlow(item, {}) : undefined,
  })
  return { run, item, calls, events }
}

test('desktop and Android dispatch YAML in order with checks before and between steps', async () => {
  for (const android of [false, true]) {
    const f = sample({ android, reuse: !android })
    const result = await f.run()
    assert.equal(result.outcome, 'passed', result.actual)
    assert.deepEqual(f.calls, ['skill', '前置检查', 'Tap/设置', 'Tap/参数', '核对/表单可见',
      'Input/编号/0010', 'Input/备注/测试', '核对/已填写', '根据页面提示选择栏目', '核对/栏目已选'])
    assert.equal(f.events.filter(e => e.step.startsWith('步骤 ') && e.screenshot).length, 3)
  }
})

test('a missing precondition, a failed earlier assertion or an input failure prevents all following actions', async () => {
  const blocked = sample({ ready: false })
  await assert.rejects(blocked.run(), /执行前检查/)
  assert.deepEqual(blocked.calls, ['skill', '前置检查'])
  const failed = sample({ failAt: '表单可见' })
  assert.equal((await failed.run()).outcome, 'failed')
  assert.equal(failed.calls.at(-1), '核对/表单可见')
  const input = sample({ failAt: '编号' })
  assert.equal((await input.run()).outcome, 'error')
  assert.equal(input.calls.at(-1), 'Input/编号/0010')
})

test('invalid YAML is rejected before any interaction even with a fresh checksum', async () => {
  for (const alter of [
    d => d.tasks.shift(), d => d.tasks.splice(1, 1), d => d.tasks.reverse(),
    d => d.tasks[2].flow.pop(), d => { d.tasks[1].continueOnError = true },
    d => d.tasks[2].flow.unshift({ javascript: '1' }), d => { d.tasks[3].flow[0].aiAct = '其他操作' },
    d => { d.tasks[1].flow[0].aiTap = '$' + '{TEST}' }, d => { d.interface = { module: 'other' } },
  ]) {
    const f = sample({ alter })
    await assert.rejects(f.run(), /YAML/)
    assert.deepEqual(f.calls, [])
  }
  const f = sample()
  f.item.midscene_yaml += ' '
  await assert.rejects(f.run(), /YAML/)
})

test('a missing first tap acknowledgement prevents even the second tap of the same step', async () => {
  const f = sample({ noAck: '设置' })
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.match(result.actual, /点击未确认/)
  assert.deepEqual(f.calls, ['skill', '前置检查'])
})

test('aiAct cannot pass an explicit click without dispatching it', async () => {
  const step = '点击右侧当前库名，展开列表'
  const f = sample({ alter: d => {
    d.tasks[3].name = '步骤 3 · ' + step
    d.tasks[3].flow[0].aiAct = step
  } })
  f.item.actions[2] = step
  const result = await f.run()
  assert.equal(result.outcome, 'uncertain')
  assert.match(result.actual, /没有执行记录/)
  assert.equal(f.calls.at(-1), step)
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { splitButtonChecks } from './button-state.mjs'

const jpeg = await sharp({ create: { width: 120, height: 80, channels: 3, background: 'white' } }).jpeg().toBuffer()
const button = (name, enabled) => ({
  role: 'Button', label: createHash('sha256').update(name).digest('hex'), enabled,
})
const compound = '2、工件库名称旁显示上限 20 个字符、当前 21 个字符。“确定”禁用，窗口保持打开。'
const pass = { id: 1, frames: [1], status: 'pass', actual: '显示 20/21 字符提示，窗口保持打开' }

async function run(expected, snapshots, answers = [], { final = false, count = 1, retry = false } = {}) {
  const events = [], queries = [], reports = []
  let reads = 0, actions = 0
  const device = { guardsActions: retry }
  if (snapshots) device.controls = async () => snapshots[reads++] ?? []
  const agent = {
    setAIContext() {},
    async recordToReport(title, entry) { reports.push({ title, ...entry }) },
    aiBoolean: async () => true,
    async aiAct() { actions++ },
    createInsight: () => ({ aiQuery: async prompt => {
      queries.push(JSON.parse(prompt.split('\n').at(-1)))
      return { checks: answers.shift() }
    } }),
  }
  const result = await executeDesktopCase(agent, '示例', {
    expected, assertions: [expected], actions: Array(count).fill('在名称框填入测试数据'),
    policy: { verification: final ? 'final' : 'step' }, skills: [],
  }, e => events.push(e), new AbortController().signal, { device, capture: async () => jpeg })
  return { result, events, queries, actions, reads, reports }
}

test('compound assertions use disabled UIA state and still inspect the length warning and open dialog', async () => {
  const rows = [button('取消', true), button('确定', false)]
  const { result, events, queries, reads } = await run(compound, [rows], [[pass]])
  assert.equal(result.outcome, 'passed')
  assert.equal(reads, 1)
  assert.match(events[0].actual, /确定.*IsEnabled=false/)
  assert.match(events[0].actual, /20\/21/)
  const [{ text }] = queries[0].expectations
  assert.match(text, /20.*21.*窗口保持打开/)
  assert.doesNotMatch(text, /确定|禁用/)
  assert.doesNotMatch(JSON.stringify(queries), /取消|[a-f0-9]{64}/)
})

test('an enabled button or a missing warning independently fails the same assertion', async () => {
  const wrong = await run(compound, [[button('确定', true)]], [[pass]])
  assert.equal(wrong.result.outcome, 'failed')
  assert.match(wrong.result.actual, /确定.*IsEnabled=true/)
  const missing = await run(compound, [[button('确定', false)]], [[{ ...pass, status: 'fail', actual: '无超长提示' }]])
  assert.equal(missing.result.outcome, 'failed')
  assert.match(missing.result.actual, /无超长提示/)
  assert.match(missing.result.actual, /IsEnabled=false/)
})

test('multiple exact controls need no model verdict, including captions outside the element library', async () => {
  const f = await run('「导出报表」按钮仍不可点击，"Save as"恢复可用。', [
    [button('导出报表', false), button('Save as', true), { ...button('导出报表', true), role: 'Edit' }],
  ])
  assert.equal(f.queries.length, 0)
  assert.equal(f.result.outcome, 'passed')
  assert.match(f.events[0].actual, /导出报表.*禁用/)
  assert.match(f.events[0].actual, /Save as.*可用/)
  assert.equal(f.reports.length, 1)
  assert.match(f.reports[0].content, /导出报表.*IsEnabled=false/)
  assert.match(f.reports[0].content, /Save as.*IsEnabled=true/)
  assert.ok(f.reports[0].screenshots[0].base64.endsWith(jpeg.toString('base64')))
})

test('missing, ambiguous and unsupported properties never turn a blue background into a verdict', async () => {
  for (const rows of [undefined, [], [button('确定', false), button('确定', true)], [button('确定', null)]]) {
    const f = await run('确定按钮置灰', rows && [rows], [[{ ...pass, status: 'fail', actual: '蓝色高亮' }]])
    assert.equal(f.result.outcome, 'uncertain')
    assert.equal(f.queries[0].expectations[0].button, '确定')
    assert.match(f.result.actual, /识别不确定/)
  }
})

test('visual fallback requires corroborating cues and retries only the evidence, never the action', async () => {
  const dim = { id: 1, frames: [1], cues: { text: 'disabled', icon: 'disabled' } }
  const strong = { ...dim, cues: { text: 'enabled', comparison: 'enabled' } }
  const mixed = { ...dim, cues: { text: 'disabled', icon: 'enabled' } }
  const f = await run('“提交”禁用', undefined, [[mixed], [dim]], { retry: true })
  assert.equal(f.result.outcome, 'passed')
  assert.equal(f.actions, 1)
  assert.equal(f.queries.length, 2)
  assert.match(f.events[0].actual, /视觉.*禁用/)
  assert.equal((await run('“提交”禁用', undefined, [[strong]])).result.outcome, 'failed')
  const fresh = await run('“提交”禁用', [[], [button('提交', true)]], [[mixed]], { retry: true })
  assert.equal(fresh.reads, 2)
  assert.equal(fresh.result.outcome, 'failed')
  assert.equal(fresh.actions, 1)
})

test('final verification reads each step, never applying the last state to a different frame', async () => {
  const f = await run('1、输入前，“继续”禁用。\n2、输入后，“继续”可用。', [
    [button('继续', false)], [button('继续', true)],
  ], [[pass, { id: 2, frames: [1] }, { ...pass, id: 3, frames: [2] }, { id: 4, frames: [2] }]], { final: true, count: 2 })
  assert.equal(f.reads, 2)
  assert.equal(f.result.outcome, 'passed')
  assert.match(f.result.actual, /步骤 1.*IsEnabled=false/)
  assert.match(f.result.actual, /步骤 2.*IsEnabled=true/)
})

test('conditional expectations and other uses of availability retain their meaning', async () => {
  for (const expected of ['若内容超长，“保存”禁用，否则可用。', '网络不可用，显示“提交”失败。']) {
    const f = await run(expected, [[button('保存', true)]], [[pass]])
    assert.deepEqual(f.queries[0].expectations, [{ id: 1, text: expected }])
  }
})

test('a shared predicate checks both buttons, while alternatives and conditions stay intact', async () => {
  const expected = '新建窗口保持打开，三项输入保留，“确定”和“取消”可用。'
  const f = await run(expected, [[button('确定', true), button('取消', false)]], [[pass]])
  assert.equal(f.result.outcome, 'failed')
  assert.match(f.result.actual, /确定.*IsEnabled=true/)
  assert.match(f.result.actual, /取消.*IsEnabled=false/)
  assert.equal(f.queries[0].expectations[0].text, '新建窗口保持打开，三项输入保留')
  for (const text of ['“确认”禁用，或“返回”可用。', '如果提交成功，“继续”可用。', '输入框显示“确定”不可用。']) {
    assert.deepEqual(splitButtonChecks(text), [{ text }])
  }
})

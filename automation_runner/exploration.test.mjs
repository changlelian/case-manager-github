import test from 'node:test'
import assert from 'node:assert/strict'
import sharp from 'sharp'
import { ComputerAgent } from '@midscene/computer'
import { platformModelOptions } from './platform-model.mjs'
import { WindowDevice } from './window-device.mjs'
import { applySkillContext } from './skill-context.mjs'
import { explorationSchedule, exploreModule } from './exploration.mjs'

const module = '新建工件库'
const item = { id: 9977, module, skills: [
  { kind: 'overview', id: 1, body: '客户端概览' },
  { kind: 'module', module, id: 2, body: '工件库规则' },
] }
const spec = { module, goal: '确认长名称的显示', targets: ['当前工件库', '详情面板'], rounds: 1 }
const observation = { observation: '列表已收起', concern: '', next: 1 }
const restored = { observation: '展开后名称截断，收起后选中项一致', concern: '请核对长名称', opened: true, restored: true }

test('only the last case in each enabled module triggers exploration, even for interleaved modules', () => {
  const next = { ...item, id: 9976 }
  const other = { id: 8, module: 'JOB' }
  const finish = explorationSchedule([item, other, next], [spec, { module: other.module }])
  assert.equal(finish(item, 'stopped'), undefined)
  assert.deepEqual(finish(other, 'passed'), { index: 2, last: 8, spec: { module: other.module }, passed: true })
  assert.equal(finish(next, 'passed').passed, false)
  assert.equal(finish(next, 'passed'), undefined)
  assert.equal(explorationSchedule([item])(item, 'passed'), undefined)
})

const image = await sharp(Buffer.from('<svg width="240" height="120" xmlns="http://www.w3.org/2000/svg"><rect width="240" height="120" fill="white"/><path d="M90 40 L100 50 L110 40" stroke="black" stroke-width="3" fill="none"/></svg>')).jpeg().toBuffer()

function fixture(replies) {
  const events = [], taps = [], contexts = []
  const controller = new AbortController()
  const agent = {
    setAIContext(key, context) { contexts.push(context) },
    async resetDump() { this.reset = true },
    createInsight: () => ({ aiQuery: async () => replies.shift() }),
    aiQuery: async () => replies.shift(),
    async aiTap(prompt, { abortSignal }) {
      assert.equal(abortSignal, controller.signal)
      await device.guardAction('Tap', { locate: { description: prompt } })
      taps.push(prompt.match(/「(.+?)」/)[1])
    },
    aiAct: () => assert.fail('exploration must never run free-form instructions'),
  }
  const device = {
    screenshotBase64: async () => image.toString('base64'),
    actionSpace: () => assert.fail('only Midscene dispatches taps'),
  }
  const env = { agent, device, signal: controller.signal, capture: async () => image, check: async () => {}, checkControl: async () => {} }
  applySkillContext(agent, '测试窗口', false, item)
  const run = (config = spec, current = item) => exploreModule(env, current, config, async event => events.push(event))
  return { env, run, events, taps, contexts, controller }
}

test('no allowlist means observation only, with isolated Skill context and report', async () => {
  const { run, contexts, taps, events, env } = fixture([observation])
  await run({ ...spec, goal: '点击保存', targets: [] })
  assert.deepEqual(taps, [])
  assert.equal(events.length, 1)
  assert.ok(events[0].screenshot)
  assert.match(contexts[1], /客户端概览/)
  assert.match(contexts[1], /工件库规则/)
  assert.equal(contexts.at(-1), contexts[0])
  assert.equal(env.agent.reset, true)
})

test('each observation round captures a fresh screen and rotates focus without touching the UI', async () => {
  const { env, run, taps, events } = fixture([])
  const prompts = []
  let captures = 0
  env.capture = async () => { captures++; return image }
  env.agent.createInsight = () => ({ aiQuery: async prompt => { prompts.push(prompt); return observation } })
  assert.equal(await run({ ...spec, targets: [], rounds: 5 }), 5)
  assert.equal(captures, 5)
  assert.equal(events.length, 5)
  assert.match(prompts[1], /可读性/)
  assert.match(prompts[1], /列表已收起/)
  assert.match(events.at(-1).step, /第 5 轮/)
  assert.deepEqual(taps, [])
})

test('a refusal never becomes a click on a later round and cancellation stops new captures', async () => {
  const f = fixture([{ ...observation, next: 0 }, observation])
  assert.equal(await f.run({ ...spec, rounds: 2 }), 2)
  assert.deepEqual(f.taps, [])
  const stopped = fixture([observation])
  await assert.rejects(exploreModule(stopped.env, item, { ...spec, targets: [], rounds: 3 },
    () => stopped.controller.abort()), { name: 'AbortError' })
})

test('a consumed control is never clicked twice in later rounds', async () => {
  const f = fixture([observation, restored, observation, observation])
  assert.equal(await f.run({ ...spec, targets: ['当前工件库'], rounds: 3 }), 3)
  assert.deepEqual(f.taps, ['当前工件库', '当前工件库'])
  assert.equal(f.events.filter(event => event.step.startsWith('观察界面')).length, 3)
})

test('a round expands and collapses exactly one chosen control, evidence is never a case verdict', async () => {
  const { run, taps, events } = fixture([observation, restored, observation])
  await run()
  assert.deepEqual(taps, ['当前工件库', '当前工件库'])
  assert.equal(events.length, 3)
  assert.equal(events.at(-1).outcome, 'uncertain')
  assert.ok(events.every(e => e.screenshot && !e.is_result && !e.elements))
})

test('real ComputerAgent dispatches both exploratory taps without a marked screenshot or a manual click', async () => {
  const commands = []
  const device = new WindowDevice({}, {
    async request({ op }) {
      commands.push(op)
      return { width: 240, height: 120, image: image.toString('base64') }
    },
    close() {},
  })
  const data = reply => '<data-json>' + JSON.stringify(reply) + '</data-json>'
  const locate = '{"point":[417,375]}'
  const replies = [data(observation), locate, locate, data(restored)]
  const requests = []
  const options = platformModelOptions({ name: 'offline', family: 'qwen4' }, async body => {
    requests.push(JSON.stringify(body.messages))
    assert.ok(replies.length)
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    const { env } = fixture([])
    applySkillContext(agent, '测试窗口', false, item)
    await exploreModule({ ...env, agent, device, capture: () => device.evidence() }, item, spec, async () => {})
    assert.equal(requests.length, 4)
    assert.match(requests[1], /当前工件库.*展开箭头/)
    assert.match(requests[2], /当前工件库.*收起箭头/)
    assert.ok(requests.every(q => !q.includes('红圈')))
    assert.equal(commands.filter(op => op === 'tap').length, 2)
    assert.equal(device.guardAction, undefined)
  } finally { await agent.destroy() }
})

test('rejects out-of-range choices, unsafe targets, mismatched modules, uncertain and forbidden actions', async () => {
  for (const [answers, config, current] of [
    [[{ ...observation, next: 3 }]],
    [[], { ...spec, targets: ['启动激光'] }], [[], { ...spec, module: '其他' }],
    [[observation, { checks: [{ id: 1, status: 'violation', reason: '禁止展开' }] }], spec,
      { ...item, policy: { forbidden_actions: ['禁止展开'] } }],
  ]) {
    const { run, taps } = fixture(answers)
    await assert.rejects(run(config, current))
    assert.equal(taps.length, 0)
  }
})

test('a cancelled or changed screen is not clicked and a missing restore never triggers a blind retry', async () => {
  const stopped = fixture([observation])
  stopped.env.checkControl = async () => stopped.controller.abort()
  await assert.rejects(stopped.run(), { name: 'AbortError' })
  assert.equal(stopped.taps.length, 0)
  const changed = fixture([observation])
  const blank = await sharp(image).negate().toBuffer()
  const images = [blank]
  changed.env.device.screenshotBase64 = async () => images.shift().toString('base64')
  await assert.rejects(changed.run(), /已变化/)
  assert.equal(changed.taps.length, 0)
  const lost = fixture([observation])
  const tap = lost.env.agent.aiTap
  lost.env.agent.aiTap = async (...args) => {
    if (lost.taps.length) throw new Error('未找到收起箭头')
    return tap(...args)
  }
  await assert.rejects(lost.run(), error => error.unsettled === true)
  assert.equal(lost.taps.length, 1)
  assert.equal(lost.env.device.guardAction, undefined)
  assert.equal(lost.contexts.at(-1), lost.contexts[0])
})

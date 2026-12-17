import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { gunzipSync } from 'node:zlib'
import test from 'node:test'
import { ComputerAgent } from '@midscene/computer'
import sharp from 'sharp'
import { platformModelOptions } from './platform-model.mjs'
import { WindowDevice } from './window-device.mjs'
import { caseReporter } from './report.mjs'

const image = (await sharp({ create: { width: 400, height: 300, channels: 3, background: '#327abb' } })
  .jpeg().toBuffer()).toString('base64')
const locate = { center: [65, 75] }

function fixture() {
  const commands = []
  const device = new WindowDevice({}, {
    async request(data) {
      commands.push(data)
      return { width: 400, height: 300, image }
    },
    close() {},
  })
  const actions = Object.fromEntries(device.actionSpace().map(a => [a.name, a.call]))
  return { device, commands, actions }
}

test('default Qwen4 locate retry corrects malformed coordinates without replaying input', async () => {
  const { device, commands } = fixture()
  const sent = []
  const replies = ['[{"bbox_2d":[365,501,637,541],"label":"操作员"}]', '{"point":[501,521]}']
  const options = platformModelOptions({ name: 'qwen4-max', family: 'qwen4' }, async body => {
    sent.push(JSON.stringify(body))
    return { choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }] }
  })
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    await agent.aiInput('操作员', { value: '王工' })
    assert.equal(sent.length, 2)
    assert.match(sent[1], /Missing required coordinate/)
    assert.deepEqual(commands.filter(c => ['tap', 'text'].includes(c.op)).map(c => c.op), ['tap', 'text'])
  } finally {
    await agent.destroy()
  }
})

test('Midscene visual planning produces one client-relative tap with no native desktop driver', async () => {
  const { device, commands } = fixture()
  const replies = [
    '<planning>click</planning><log>click</log><action-type>Tap</action-type>' +
      '<action-param-json>{"locate":{"prompt":"button","bbox_2d":[100,100,300,200]}}</action-param-json>',
    '<planning>done</planning><complete success="true">ok</complete>',
  ]
  const options = platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 10 }, async () => ({
    choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: replies.shift() } }],
  }))
  const agent = new ComputerAgent(device, { generateReport: false, ...options })
  try {
    assert.equal(await agent.aiAct('Click the button', { cacheable: false }), 'ok')
    const actions = commands.filter(c => c.op !== 'capture' && c.op !== 'size')
    assert.equal(actions.length, 1)
    assert.equal(actions[0].op, 'tap')
    assert.ok(Math.abs(actions[0].x - 80) <= 2 && Math.abs(actions[0].y - 45) <= 2)
    const raw = await caseReporter(agent)({ outcome: 'failed', actual: '未切换' }, Buffer.from(image, 'base64'))
    const { executions } = JSON.parse(gunzipSync(raw))
    assert.ok(executions.some(e => e.tasks.some(t => t.subType === 'Tap')))
    assert.equal(executions.at(-1).tasks[0].status, 'failed')
  } finally { await agent.destroy() }
})

test('all pointer and text primitives are bound to the same window', async () => {
  const { device, commands, actions } = fixture()
  assert.deepEqual(Object.keys(actions).sort(),
    ['ClearInput', 'DoubleClick', 'Hover', 'Input', 'KeyboardPress', 'RightClick', 'Scroll', 'Tap'])
  await device.screenshotBase64()
  await actions.DoubleClick({ locate })
  await actions.RightClick({ locate })
  await actions.Hover({ locate })
  await actions.Scroll({ locate, direction: 'up', distance: 100 })
  await actions.Input({ locate, value: '新名称 Test' })
  await actions.KeyboardPress({ keyName: 'Enter' })
  await device.evidence()
  assert.deepEqual(commands, [
    { op: 'capture' }, { op: 'double', x: 65, y: 75 }, { op: 'right', x: 65, y: 75 },
    { op: 'hover', x: 65, y: 75 }, { op: 'wheel', x: 65, y: 75, horizontal: false, delta: 120 },
    { op: 'tap', x: 65, y: 75, replace: true }, { op: 'text', text: '新名称 Test', replace: true },
    { op: 'key', key: 13 }, { op: 'evidence' },
  ])
})

test('evidence alone cannot authorize actions, shortcuts, invalid points or cancelled clicks', async () => {
  const { device, commands, actions } = fixture()
  await device.evidence()
  await assert.rejects(actions.Tap({ locate }), /缺少目标窗口截图/)
  await device.screenshotBase64()
  for (const center of [[-1, 2], [400, 0], [0, 300], [NaN, 1]]) {
    await assert.rejects(actions.Tap({ locate: { center } }), /坐标/)
  }
  await assert.rejects(actions.KeyboardPress({ keyName: 'Alt+Tab' }), /快捷键/)
  device.signal = AbortSignal.abort(new Error('用例已停止'))
  await assert.rejects(actions.Tap({ locate }), /用例已停止/)
  assert.deepEqual(commands.map(c => c.op), ['evidence', 'capture'])
})

test('Windows rejects a missing executable without falling back to a screen capture', {
  skip: process.platform !== 'win32',
}, async () => {
  const device = new WindowDevice({ windowsLaunch: { path: `C:\\tests\\${randomUUID()}.exe` }, targetName: 'Desktop' })
  try {
    await assert.rejects(device.screenshotBase64(), /未找到目标软件窗口/)
    await assert.rejects(device.evidence(), /未找到目标软件窗口/)
  } finally { await device.destroy() }
})

import assert from 'node:assert/strict'
import test from 'node:test'
import { AndroidAgent } from '@midscene/android'
import { ComputerAgent } from '@midscene/computer'
import sharp from 'sharp'
import { platformModelOptions } from './platform-model.mjs'
import { verifyEvidence } from './assertions.mjs'
import { applySkillContext } from './skill-context.mjs'
import { exploreModule } from './exploration.mjs'

const model = { name: 'qwen3.8-flash', family: 'qwen3', timeout_seconds: 30 }

test('missing or disabled platform configuration cannot fall back to the local environment', () => {
  assert.throws(() => platformModelOptions(null), /未收到平台视觉模型/)
  assert.throws(() => platformModelOptions({ error: '当前模型已停用' }), /当前模型已停用/)
  assert.throws(() => platformModelOptions({ ...model, family: '' }), /平台视觉模型/)
})

for (const [target, Agent] of [['Windows', ComputerAgent], ['Android', AndroidAgent]]) {
  test(`${target} Midscene receives only the active module context and restores the case context after exploration`, async () => {
    const device = {
      interfaceType: 'test', setAppNameMapping() {}, actionSpace: () => [],
      screenshotBase64: async () => assert.fail('observation must use the captured evidence'),
      destroy: async () => {},
    }
    const jpeg = await sharp({ create: { width: 320, height: 240, channels: 3, background: 'white' } }).jpeg().toBuffer()
    const requests = []
    const options = platformModelOptions(model, async body => {
      requests.push(JSON.stringify(body))
      return { model: model.name, choices: [{ index: 0, finish_reason: 'stop',
        message: { role: 'assistant', content: '<data-json>{"observation":"白色画面","concern":"面板不可见","next":0}</data-json>' } }] }
    })
    const agent = new Agent(device, { generateReport: false, ...options })
    const current = { module: '工件库', skills: [{ kind: 'module', body: '核对本模块界面' }],
      policy: { forbidden_actions: ['禁止创建数据'] } }
    try {
      applySkillContext(agent, '软件', target === 'Android', current)
      const original = agent.userContexts.default
      const events = []
      await exploreModule({ agent, signal: new AbortController().signal, capture: async () => jpeg, check: async () => {} },
        current, { module: current.module, goal: '检查名称显示', targets: [], rounds: 1 }, event => events.push(event))
      assert.equal(requests.length, 1)
      for (const phrase of ['检查名称显示', '核对本模块界面', '禁止创建数据']) assert.ok(requests[0].includes(phrase), phrase)
      assert.equal(events[0].outcome, 'uncertain')
      assert.equal(agent.userContexts.default, original)
      assert.equal(agent.dump.executions.length, 0)
    } finally {
      await agent.destroy()
    }
  })

  test(`${target} Midscene evaluates the exact recorded frames in order in one request`, async () => {
    const device = {
      interfaceType: 'test', setAppNameMapping() {}, actionSpace: () => [],
      screenshotBase64: async () => assert.fail('must use the recorded screenshots'),
      destroy: async () => {},
    }
    const frames = await Promise.all(['red', 'green', 'blue'].map(async (background, index) => ({
      number: index + 1, time: Date.now() + index, action: ['展开菜单', '打开弹窗', '提交'][index],
      image: await sharp({ create: { width: 320, height: 240, channels: 3, background } }).jpeg().toBuffer(),
    })))
    const requests = []
    const options = platformModelOptions(model, async body => {
      requests.push(body)
      const checks = [
        { id: 1, status: 'pass', frames: [1], actual: '菜单已展开' },
        { id: 2, status: 'pass', frames: [2], actual: '弹窗已出现' },
        { id: 3, status: 'pass', frames: [3], actual: '弹窗已关闭' },
      ]
      return { model: model.name, choices: [{ index: 0, finish_reason: 'stop',
        message: { role: 'assistant', content: '<data-json>' + JSON.stringify({ checks }) + '</data-json>' } }] }
    })
    const agent = new Agent(device, { generateReport: false, ...options })
    try {
      const result = await verifyEvidence(agent, '菜单展开\n弹窗出现\n弹窗关闭', frames, new AbortController().signal)
      assert.equal(result.outcome, 'passed')
      assert.equal(requests.length, 1)
      const images = requests[0].messages.flatMap(m => m.content).filter(p => p.type === 'image_url')
      assert.deepEqual(images.map(p => p.image_url.url), frames.map(f => 'data:image/jpeg;base64,' + f.image.toString('base64')))
      assert.equal(result.screenshot, frames.at(-1).image)
    } finally {
      await agent.destroy()
    }
  })

  test(`${target} Midscene uses a task-bound non-streaming client for screenshots`, async () => {
    const png = await sharp({ create: { width: 320, height: 240, channels: 3, background: '#ff0000' } }).png().toBuffer()
    const device = {
      interfaceType: 'test',
      setAppNameMapping() {},
      actionSpace: () => [],
      size: async () => ({ width: 320, height: 240 }),
      screenshotBase64: async () => 'data:image/png;base64,' + png.toString('base64'),
      destroy: async () => {},
      describe: () => 'synthetic',
      url: () => 'synthetic',
    }
    const sent = []
    const options = platformModelOptions(model, async (body, signal, timeoutMs) => {
      sent.push({ body, timeoutMs })
      return { model: model.name, choices: [{ index: 0, finish_reason: 'stop',
        message: { role: 'assistant', content: '<observation>Red</observation><data-json>{"result":true}</data-json>' } }] }
    })
    const agent = new Agent(device, { generateReport: false, ...options })
    try {
      assert.equal(await agent.aiBoolean('Is the image red?'), true)
      assert.equal(sent.length, 1)
      const [{ body, timeoutMs }] = sent
      assert.deepEqual(Object.keys(options.modelConfig).sort(), [
        'MIDSCENE_MODEL_API_KEY', 'MIDSCENE_MODEL_BASE_URL', 'MIDSCENE_MODEL_FAMILY', 'MIDSCENE_MODEL_NAME',
      ])
      assert.equal(timeoutMs, 180000)
      assert.equal(body.model, model.name)
      assert.equal(body.stream, false)
      assert.ok(body.messages.flatMap(m => m.content).some(part => part.image_url?.url.startsWith('data:image/')))
      assert.ok(!JSON.stringify(body).includes('platform-managed'))
    } finally {
      await agent.destroy()
    }
  })
}

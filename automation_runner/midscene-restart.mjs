import { createCaseRunner } from '@midscene/test'
import { createMidsceneNodes } from '@midscene/test/midscene'
import { defineAction, z } from '@midscene/core/device'
import sharp from 'sharp'

// A private Midscene Test workflow. Its actions are never registered on the
// business Agent or exposed to the model, user-authored YAML or Skill text.
export async function restartWithMidscene({ packageName, image, close, launch, signal }) {
  const android = packageName !== undefined
  const Agent = android ? (await import('@midscene/android')).AndroidAgent
    : (await import('@midscene/computer')).ComputerAgent
  const names = android ? ['Terminate', 'Launch'] : ['CloseBoundWindow', 'LaunchBoundWindow']
  const steps = android ? [{ terminate: packageName }, { launch: packageName }]
    : names.map(name => ({ action: { name } }))
  const commands = [close, launch]
  let position = 0
  const actions = names.map((name, index) => defineAction({
    name, description: name,
    paramSchema: android ? z.strictObject({ uri: z.literal(packageName) }) : z.strictObject({}),
    async call() {
      signal.throwIfAborted()
      if (index !== position) throw new Error('重启操作顺序错误。')
      await commands[index]()
      position++
    },
  }))

  // Action-space calls require a UI context even for non-visual operations.
  // Freeze only the failing application's frame. Never capture another app
  // or the desktop between termination and launch. Readiness uses a fresh Agent.
  if (!image?.length) throw new Error('无法获取被测应用的重启前截图。')
  const { width, height } = await sharp(image).metadata()
  const device = {
    interfaceType: android ? 'android' : 'computer',
    describe: () => '已绑定的测试应用',
    actionSpace: () => actions,
    size: async () => ({ width, height }),
    screenshotBase64: async () => 'data:image/jpeg;base64,' + image.toString('base64'),
    // Never resolve aliases. Only the exact package is permitted.
    setAppNameMapping() {},
  }
  const agent = new Agent(device, { generateReport: false })
  try {
    await agent.freezePageContext()
    const nodes = createMidsceneNodes({ agentClass: Agent, getAgent: () => agent })
      .filter(node => android ? ['terminate', 'launch'].includes(node.name) : node.name === 'action')
    const result = await createCaseRunner({ nodes }).run({ name: '重启测试应用', steps })
    signal.throwIfAborted()
    if (result.status !== 'success' || position !== 2) throw new Error('Midscene 未完成软件重启。')
    return result.steps.map(step => step.input.name ?? step.node)
  } finally {
    await agent.destroy()
  }
}

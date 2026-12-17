import { createHash } from 'node:crypto'
import { parseYamlScript } from '@midscene/core/yaml'
import { GuardStop } from './step-guard.mjs'

const keys = (obj, ...allowed) => obj && typeof obj === 'object' && !Array.isArray(obj) &&
  Object.keys(obj).length === allowed.length && allowed.every(key => Object.hasOwn(obj, key))
const text = value => typeof value === 'string' && value.trim().length > 0

// Compile the SDK's tasks/flow document into bounded per-step calls. Never
// launch a YAML target, load arbitrary modules, interpolate host variables,
// or let script options change the model, Skill, recovery or error policy.
export function readYamlCase(item, android) {
  const fail = reason => { throw new Error('用例 #' + item.id + ' YAML ' + reason) }
  const source = item.midscene_yaml
  if (!text(source) || source.includes('$' + '{') ||
      createHash('sha256').update(source).digest('hex') !== item.yaml_sha256) {
    fail('快照缺失、含未转义变量或校验失败，请核对平台与执行器版本。')
  }
  let script
  try { script = parseYamlScript(source) } catch { fail('格式错误。') }
  const target = android ? 'android' : 'computer'
  if (!keys(script, target, 'tasks', ...(item.test_data ? ['agent'] : [])) || !keys(script[target]) ||
      !Array.isArray(script.tasks) || !item.actions?.length || item.actions.length > 12) fail('目标或任务结构不符。')
  if (item.test_data && (!keys(script.agent, 'aiContexts') || !keys(script.agent.aiContexts, 'default') ||
      script.agent.aiContexts.default !== '测试数据：' + item.test_data)) fail('测试数据与快照不一致。')
  const tasks = [...script.tasks]
  const hasPreconditions = text(item.preconditions)
  if (hasPreconditions) {
    const pre = tasks.shift()
    if (!keys(pre, 'name', 'flow') || pre.name !== '前置条件' || !Array.isArray(pre.flow) || pre.flow.length !== 1 ||
        !keys(pre.flow[0], 'aiAssert') || pre.flow[0].aiAssert !== item.preconditions) fail('前置条件缺失或被改动。')
  }
  const perStep = item.policy.verification === 'step'
  if (tasks.length !== item.actions.length || (perStep && item.assertions?.length !== tasks.length)) {
    fail('缺少前序步骤或预期结果。')
  }
  const assertions = []
  const yamlFlows = tasks.map((task, i) => {
    const action = item.actions[i]
    const invalid = () => fail('第 ' + (i + 1) + ' 步与审核顺序不一致、存在未知操作或缺少断言。')
    if (!keys(task, 'name', 'flow') || !text(action) || task.name !== '步骤 ' + (i + 1) + ' · ' + action ||
        !Array.isArray(task.flow)) invalid()
    const flow = [...task.flow]
    if (perStep || i === tasks.length - 1) {
      const assertion = flow.pop()
      if (!keys(assertion, 'aiAssert') || !text(assertion.aiAssert) ||
          assertion.aiAssert !== (perStep ? item.assertions[i] : item.expected)) invalid()
      assertions.push(assertion.aiAssert)
    }
    if (!flow.length || flow.length > 48) invalid()
    for (const node of flow) {
      if (keys(node, 'aiTap') && text(node.aiTap)) continue
      if (keys(node, 'aiInput', 'value') && text(node.aiInput) && text(node.value) && node.value.length <= 4096) continue
      if (keys(node, 'aiWaitFor') && text(node.aiWaitFor)) continue
      if (keys(node, 'aiAct') && flow.length === 1 && node.aiAct === action) continue
      invalid()
    }
    return flow
  })
  return { ...item, yamlFlows, assertions: perStep ? assertions : [], expected: assertions.join('\n'),
    policy: { ...item.policy, check_preconditions: hasPreconditions || item.policy.check_preconditions } }
}

// The same guarded device handles every node. Direct action-space calls are
// the SDK primitives behind aiTap/aiInput and also take the step abort signal.
export async function runYamlActions(nodes, guard, cursor = 0) {
  const { agent, signal } = guard.env
  if (cursor !== guard.history.length) throw new GuardStop('YAML 前序操作缺少执行记录。')
  if (guard.route) return guard.runRoute()
  for (const node of nodes.slice(cursor)) {
    signal.throwIfAborted()
    if (node.aiWaitFor) {
      await agent.aiWaitFor(node.aiWaitFor, { abortSignal: signal })
      continue
    }
    const input = Boolean(node.aiInput)
    const args = { locate: { prompt: node.aiInput ?? node.aiTap } }
    if (input) Object.assign(args, { value: node.value, mode: 'replace' })
    const count = guard.history.length
    guard.yamlNode = node
    try {
      await agent.callActionInActionSpace(input ? 'Input' : 'Tap', args, signal)
    } finally {
      guard.yamlNode = null
    }
    if (guard.stop) throw guard.stop
    if (guard.history.length !== count + 1) throw new GuardStop('YAML 动作未确认完成，停止后续操作。')
  }
  return '已按 YAML 顺序执行'
}

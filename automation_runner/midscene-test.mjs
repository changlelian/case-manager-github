import { createHash } from 'node:crypto'
import { mkdtemp, rmdir, unlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { collectWorkflowDocument, runWorkflowDocument } from '@midscene/test'
import { createMidsceneNodes } from '@midscene/test/midscene'
import { applySkillContext } from './skill-context.mjs'
import { nativeActions } from './native-actions.mjs'

export const nativeFormat = 'midscene-test/v1'
const allowed = new Set(['aiAct', 'aiTap', 'aiInput', 'aiKeyboardPress', 'aiWaitFor', 'aiAssert'])

function resolver(agentClass, getAgent) {
  const nodes = createMidsceneNodes({ agentClass, getAgent })
  return name => allowed.has(name) ? nodes.find(node => node.name === name) : undefined
}

// The public collector accepts a filename. Never let the document choose
// a path, project config, custom Node, host variable or Agent.
export async function readNativeCase(item, android) {
  const fail = why => { throw new Error('用例 #' + item.id + ' Midscene Test ' + why) }
  const source = item.midscene_yaml
  if (item.yaml_format !== nativeFormat || typeof source !== 'string' || source.includes('$' + '{') ||
      createHash('sha256').update(source).digest('hex') !== item.yaml_sha256) fail('脚本快照校验失败。')
  const agentClass = android ? (await import('@midscene/android')).AndroidAgent :
    (await import('@midscene/computer')).ComputerAgent
  const resolveNode = resolver(agentClass, () => { throw new Error('只读校验阶段不可执行。') })
  const dir = await mkdtemp(join(tmpdir(), 'case-manager-'))
  const sourcePath = 'case.yaml'
  const absolutePath = join(dir, sourcePath)
  let document
  try {
    await writeFile(absolutePath, source, { flag: 'wx', mode: 0o600 })
    try {
      document = collectWorkflowDocument({ projectId: 'case-manager', sourcePath, absolutePath },
        { resolveNode, env: Object.create(null), variables: { CM_DOLLAR: '$' } })
    } finally {
      await unlink(absolutePath)
    }
  } finally {
    await rmdir(dir)
  }

  const { beforeAll, beforeEach, afterEach, afterAll } = document.lifecycle
  const single = document.cases[0]?.definition
  const sizes = item.yaml_step_sizes
  if (document.cases.length !== 1 || single.name !== '#' + item.id + ' · ' + item.title ||
      beforeAll.length || afterEach.length || afterAll.length || !Array.isArray(sizes) ||
      sizes.length !== item.actions?.length || !sizes.length || sizes.length > 12) fail('用例或步骤数量不匹配。')
  for (const step of [...beforeEach, ...single.steps]) {
    const node = resolveNode(step.node)
    if (!node || step.meta.continueOnError || step.meta.timeoutMs != null ||
        (step.input.options && (step.node !== 'aiInput' ||
          Object.keys(step.input.options).some(k => !['mode', 'autoDismissKeyboard'].includes(k)))) ||
        !node.inputSchema.safeParse(step.input).success ||
        (step.node === 'aiKeyboardPress' ? step.input.keyName !== 'Space' :
          typeof step.input.prompt !== 'string' || !step.input.prompt.trim())) fail('含不支持的节点或参数。')
  }
  const ready = item.policy.ready_condition ?? []
  const pre = [...ready, ...(item.preconditions ?? '').split(/\r\n?|\n|<br\s*\/?>/i)
    .map(s => s.trim()).filter(Boolean)]
  const checks = beforeEach.filter(s => s.node === 'aiAssert')
  if (ready.some((_, i) => beforeEach[i]?.node !== 'aiAssert') ||
      checks.length !== pre.length || checks.some((s, i) => s.input.prompt !== pre[i]) ||
      beforeEach.some(s => s.node !== 'aiAssert' && (s.node !== 'aiAct' || !item.policy.preparation))) {
    fail('前置条件缺失或不符合准备权限。')
  }
  const positions = []
  let offset = 0
  for (const [index, size] of sizes.entries()) {
    if (!Number.isInteger(size) || size < 1 || size > 49) fail('步骤分组无效。')
    const group = single.steps.slice(offset, offset + size)
    const expected = item.policy.verification === 'step' ? item.assertions?.[index] :
      index === sizes.length - 1 ? item.expected : null
    if (group.length !== size) fail('步骤不完整。')
    if (expected !== null) {
      const check = group.pop()
      if (!expected || check.node !== 'aiAssert' || check.input.prompt !== expected) fail('步骤缺少对应的断言。')
    }
    if (!group.length ||
        group.some(s => s.node === 'aiAssert' || (s.node === 'aiAct' &&
          (group.length !== 1 || s.input.prompt !== item.actions[index])))) fail('前序步骤或对应的断言不完整。')
    for (let j = 0; j < size; j++) positions.push(index)
    offset += size
  }
  const end = item.policy.completion_condition ?? []
  if (offset + end.length !== single.steps.length || end.some((s, i) =>
    single.steps[offset + i].node !== 'aiAssert' || single.steps[offset + i].input.prompt !== s)) fail('结束条件不一致。')
  return { ...item, native: { document, agentClass, positions, android } }
}

export async function runNativeCase(agent, targetName, item, record, signal, options) {
  const { document, agentClass, positions, android } = item.native
  const { onPreparation, retry } = options
  let { device } = options
  signal.throwIfAborted()
  const config = item.policy.preparation
  if (config && (!Number.isInteger(config.max_actions) || config.max_actions < 1 || config.max_actions > 10 ||
      !Number.isInteger(config.timeout_seconds) || config.timeout_seconds < 1 || config.timeout_seconds > 600)) {
    throw new Error('前置准备次数或时限无效。')
  }
  let actions
  const timeout = new AbortController()
  const execution = AbortSignal.any([signal, timeout.signal])
  let timer, current, failure, stopped
  const endPreparation = () => {
    clearTimeout(timer)
    onPreparation?.(undefined)
  }
  const assertActive = () => {
    execution.throwIfAborted()
    if (stopped) throw stopped
  }
  const resolveNode = resolver(agentClass, ctx => {
    assertActive()
    current.signal = AbortSignal.any([execution, ctx.signal])
    return agent
  })
  function bindAttempt(readPeers) {
    const mode = applySkillContext(agent, targetName, android, item)
    console.info('用例 #' + item.id + ' · Midscene Test · Skill 上下文' + mode)
    actions = nativeActions(item, readPeers, { agent, device, waitForControl: options.waitForControl })
    if (!device) return
    device.guardAction = async (type, args) => {
      // Do not act on a model response while the stop/lease check is reconnecting.
      await options.waitForControl?.()
      assertActive()
      try { await actions.before(current, type, args) } catch (err) { stopped = err; throw err }
      assertActive()
    }
  }
  try {
    bindAttempt(options.readPeers)
    const run = await runWorkflowDocument(document, {
      resolveNode, signal: execution,
      retry: retry ? 1 : 0,
      // Midscene decides whether a failed attempt can be repeated. Never
      // replay a guard rejection, a transport failure or an interrupted action.
      isFatalError: () => Boolean(stopped || (retry && !retry.allowed())),
      async onCaseResult(attempt) {
        if (attempt.retryDecision?.decision !== 'retry') return
        endPreparation()
        assertActive()
        if (device) delete device.guardAction
        const next = await retry.restart(failure)
        assertActive()
        agent = next.agent
        targetName = next.targetName
        device = next.device
        current = failure = undefined
        bindAttempt(next.readPeers)
      },
      onStepStart({ case: info }) {
        assertActive()
        const pre = info.phase === 'beforeEach'
        if (pre && info.stepIndex === 0 && config) {
          timer = setTimeout(() => timeout.abort(new Error('前置准备超时，未开始正式步骤。')), config.timeout_seconds * 1000)
          onPreparation?.(execution)
        }
        if (!pre && info.stepIndex === 0) endPreparation()
        const step = (pre ? document.lifecycle.beforeEach : document.cases[0].definition.steps)[info.stepIndex]
        const index = pre ? undefined : positions[info.stepIndex]
        const label = pre ? '前置条件 ' + (info.stepIndex + 1) : index == null ? '结束检查' : '步骤 ' + (index + 1)
        const prefix = retry ? (info.attemptIndex ? '重试 · ' : '首次 · ') : ''
        current = { ...step, label: prefix + label, action: item.actions[index], effects: new Set(), preIndex: pre ? info.stepIndex : null }
      },
      async onStepResult(_, step) {
        if (step.status === 'not-run') return
        if (!stopped && step.status === 'success') {
          try { await actions.after(current) } catch (err) { stopped = err }
        }
        const data = step.output?.data
        const mismatch = step.node === 'aiAssert' && data?.pass === false
        const outcome = step.status === 'success' && !stopped ? 'passed' : stopped ? 'uncertain' :
          mismatch ? (step.phase === 'beforeEach' ? 'blocked' : 'failed') : 'error'
        const actual = stopped?.message || data?.thought || data?.message || step.error?.message ||
          step.output?.summary || '已执行'
        const event = { step: current.label + ' · ' + step.node, outcome, actual,
          expected: step.input.prompt ?? step.input.keyName }
        if (outcome !== 'passed') failure ??= event
        try { await record(event) } catch (error) { stopped = error; throw error }
      },
    }).catch(error => {
      // A guard may reject a visually successful step. Preserve the recorded
      // verdict when Midscene wraps that stop at the next node boundary.
      if (failure?.outcome === 'uncertain' && stopped && error.cause === stopped &&
          error.code === 'WORKFLOW_EXECUTION_FAILURE') return error.result
      throw error
    })
    signal.throwIfAborted()
    const result = run.cases[0]
    if (result?.run?.pendingOperations?.length || run.document.pendingOperations?.length) {
      return { passed: false, outcome: 'error', unsettled: true, actual: '操作已暂停，Midscene 存在尚未结束的操作。' }
    }
    if (timeout.signal.aborted) return { passed: false, outcome: 'error', actual: timeout.signal.reason.message }
    if (failure) return { ...failure, passed: false, actual: failure.step + ' · ' + failure.actual }
    if (stopped) throw stopped
    if (run.document.status !== 'success' || result?.status !== 'success') {
      throw new Error(result?.run?.executionErrors?.[0]?.message || result?.notRunReason || 'Midscene Test 执行异常。')
    }
    return { passed: true, actual: result.attempts?.length > 1 ? '重启后从头重试通过。' : 'Midscene Test 全部步骤通过。', expected: item.expected }
  } finally {
    endPreparation()
    if (device) delete device.guardAction
  }
}

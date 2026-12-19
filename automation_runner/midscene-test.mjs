import { createHash } from 'node:crypto'
import { mkdtemp, rmdir, unlink, writeFile } from 'node:fs/promises'
import { isIPv4 } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { collectWorkflowDocument, runWorkflowDocument } from '@midscene/test'
import { createMidsceneNodes } from '@midscene/test/midscene'
import { applySkillContext } from './skill-context.mjs'
import { recoverPage } from './page-recovery.mjs'

export const nativeFormat = 'midscene-test/v1'
const allowed = new Set(['aiAct', 'aiTap', 'aiInput', 'aiKeyboardPress', 'aiWaitFor', 'aiAssert'])

function resolver(agentClass, getAgent) {
  const nodes = createMidsceneNodes({ agentClass, getAgent })
  return name => allowed.has(name) ? nodes.find(node => node.name === name) : undefined
}

// Validate the published task once. Midscene owns the actions within the node.
function validateSensorPlan(item, beforeEach, android) {
  const prep = item.policy.preparation
  if (prep?.skill_scope) {
    const grants = item.skills.filter(s => s.kind === 'overview').map(s => s.rules)
      .filter(r => r?.preparation_mode || r?.prepare_sensor || r?.reuse_sensor_ip)
    const target = prep.skill_scope.ip || ''
    if (prep.mode !== 'goal' || prep.sensor || !grants.length || (target && !isIPv4(target)) ||
        !grants.every(r => (r.preparation_mode === 'skill' || (!r.preparation_mode && r.prepare_sensor === true)) &&
          (r.reuse_sensor_ip || '') === target)) {
      throw new Error('前置准备与已发布的应用概览授权或目标不一致。')
    }
    return
  }
  const sensor = prep?.sensor
  if (!sensor) return
  const grants = item.skills.filter(s => s.kind === 'overview').map(s => s.rules)
    .filter(r => r?.prepare_sensor || r?.reuse_sensor_ip)
  const bySkill = sensor.mode === 'skill'
  const authorized = grants.length && grants.every(r => (r.prepare_sensor === true) === bySkill &&
    (r.reuse_sensor_ip || '') === (sensor.ip || ''))
  // A project grant applies to preparation only. Midscene interprets each original condition.
  if (bySkill && sensor.scope === 'preconditions') {
    if (android || !authorized || item.policy.preparation.mode !== 'goal' ||
        (sensor.ip && !isIPv4(sensor.ip)) || !beforeEach.some(s => s.node === 'aiAssert')) {
      throw new Error('前置条件缺少匹配的 Windows 目标或应用概览授权。')
    }
    return
  }
  const index = beforeEach.findIndex((s, i) => s.node === 'aiAct' &&
    (!sensor.ip || s.input.prompt.includes(sensor.ip)) && beforeEach[i + 1]?.node === 'aiAssert' &&
    beforeEach[i + 1].input.prompt === sensor.condition)
  if (android || !authorized || index < 0 || (!bySkill && (sensor.mode || !sensor.ip)) ||
      (sensor.ip && !isIPv4(sensor.ip))) {
    throw new Error('传感器准备缺少匹配的 Windows 目标、应用概览授权或前置断言。')
  }
  // Only old plans that explicitly opted into TCP verification need a second
  // source of evidence after the original assertion.
  if (!bySkill) return { ip: sensor.ip, assertion: index + 1 }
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
  // Old snapshots have no boundaries. Their only post-assert action closes the read-only list.
  const starts = item.yaml_precondition_starts ?? beforeEach.flatMap((step, i) => {
    if (i === 0) return [0]
    const isCleanup = s => s.node === 'aiAct' && s.input.prompt.startsWith('仅收起为核验展开的下拉列表')
    const previous = beforeEach[i - 1]
    return isCleanup(previous) || (previous.node === 'aiAssert' && !isCleanup(step)) ? [i] : []
  })
  if (!Array.isArray(starts) || starts.length !== checks.length || starts.some((start, i) =>
    !Number.isInteger(start) || (i === 0 ? start !== 0 : start <= starts[i - 1]) ||
    beforeEach.slice(start, starts[i + 1]).filter(s => s.node === 'aiAssert').length !== 1)) {
    fail('前置条件分组无效。')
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
  const legacyPeer = validateSensorPlan(item, beforeEach, android)
  return { ...item, native: { document, agentClass, positions, android, legacyPeer, starts } }
}

export async function runNativeCase(agent, targetName, item, record, signal, options) {
  const { document, agentClass, positions, android, legacyPeer, starts } = item.native
  const { onPreparation, retry } = options
  let { device, readPeers } = options
  signal.throwIfAborted()
  const config = item.policy.preparation
  if (config && (!Number.isInteger(config.max_actions) || config.max_actions < 1 || config.max_actions > 10 ||
      !Number.isInteger(config.timeout_seconds) || config.timeout_seconds < 1 || config.timeout_seconds > 600)) {
    throw new Error('前置准备次数或时限无效。')
  }
  let timeout, timer, current, failure, uncertain, recoveryBlock
  let preparing = false
  let prepared = 0
  const endPreparation = () => {
    clearTimeout(timer)
    if (preparing) {
      preparing = false
      applySkillContext(agent, targetName, android, item)
    }
    onPreparation?.(undefined)
  }
  const assertActive = () => {
    current.signal.throwIfAborted()
    if (uncertain) throw uncertain
  }
  async function bindAttempt() {
    if (legacyPeer && !readPeers) throw new Error('旧版指定 IP 任务需要 Windows TCP 核验能力。')
    const mode = applySkillContext(agent, targetName, android, item)
    console.info('用例 #' + item.id + ' · Midscene Test · Skill 上下文' + mode)
    if (item.policy.page_recovery) {
      recoveryBlock = await recoverPage({ agent, device, item, record, signal: current.signal, onPreparation,
        checkControl: options.waitForControl })
      assertActive()
      if (recoveryBlock) throw new Error(recoveryBlock.actual)
    }
    if (!device) return
    device.beforeDispatch = async () => {
      await options.waitForControl?.()
      assertActive()
      if (current.preIndex != null && config && ++prepared > config.max_actions) {
        uncertain = new Error('本条前置条件已达到操作次数上限（' + config.max_actions + ' 次）。')
        throw uncertain
      }
    }
  }
  async function beginStep(ctx) {
    const info = ctx.case
    const first = !current
    const pre = info.phase === 'beforeEach'
    const newCondition = pre && config && starts.includes(info.stepIndex)
    if (first || newCondition) {
      clearTimeout(timer)
      timeout = new AbortController()
      prepared = 0
    }
    const index = pre ? undefined : positions[info.stepIndex]
    const label = pre ? '前置条件 ' + (info.stepIndex + 1) : index == null ? '结束检查' : '步骤 ' + (index + 1)
    const prefix = retry ? (info.attemptIndex ? '重试 · ' : '首次 · ') : ''
    current = { label: prefix + label, preIndex: pre ? info.stepIndex : null,
      signal: AbortSignal.any([signal, timeout.signal, ctx.signal]) }
    assertActive()
    if (first) await bindAttempt()
    if (newCondition) {
      if (first && config.mode === 'goal') {
        preparing = true
        applySkillContext(agent, targetName, android, item, true)
      }
      const budget = timeout
      timer = setTimeout(() => budget.abort(new Error(
        '本条前置准备超时（' + config.timeout_seconds + ' 秒），未开始正式步骤。')), config.timeout_seconds * 1000)
      onPreparation?.(AbortSignal.any([signal, timeout.signal]))
    }
    if (!pre && info.stepIndex === 0) endPreparation()
  }

  // Keep recovery and verification inside the native attempt. Errors thrown
  // from workflow lifecycle callbacks are infrastructure failures, not retries.
  const resolve = resolver(agentClass, () => agent)
  function resolveNode(name) {
    const node = resolve(name)
    if (!node) return
    return {
      ...node,
      async execute(ctx) {
        await beginStep(ctx)
        const output = await node.execute({ ...ctx, signal: current.signal })
        assertActive()
        if (legacyPeer && current.preIndex === legacyPeer.assertion && output?.data?.pass !== false) {
          try {
            const peers = await readPeers(current.signal)
            if (peers.length !== 1 || peers[0] !== legacyPeer.ip) {
              uncertain = new Error('未能核实客户端已连接指定传感器 ' + legacyPeer.ip + '，未进入正式步骤。')
            }
          } catch (error) { uncertain = error }
          assertActive()
        }
        if (current.preIndex != null && config && (starts.includes(current.preIndex + 1) ||
            current.preIndex + 1 === document.lifecycle.beforeEach.length)) clearTimeout(timer)
        return output
      },
    }
  }
  try {
    const run = await runWorkflowDocument(document, {
      resolveNode, signal,
      retry: retry ? 1 : 0,
      isFatalError: () => signal.aborted || Boolean(retry && !retry.allowed()),
      async onCaseResult(attempt) {
        if (attempt.retryDecision?.decision !== 'retry') return
        endPreparation()
        signal.throwIfAborted()
        if (device) delete device.beforeDispatch
        const next = await retry.restart(recoveryBlock ?? failure)
        signal.throwIfAborted()
        agent = next.agent
        targetName = next.targetName
        device = next.device
        readPeers = next.readPeers
        current = failure = recoveryBlock = uncertain = timeout = undefined
      },
      async onStepResult(_, step) {
        // Recovery has already recorded its own evidence. The YAML step never ran.
        if (step.status === 'not-run' || recoveryBlock) return
        const data = step.output?.data
        const mismatch = step.node === 'aiAssert' && data?.pass === false
        const outcome = uncertain ? 'uncertain' : step.status === 'success' ? 'passed' :
          mismatch ? (step.phase === 'beforeEach' ? 'blocked' : 'failed') : 'error'
        const actual = uncertain?.message || timeout?.signal.reason?.message || data?.thought || data?.message ||
          step.error?.message || step.output?.summary || '已执行'
        const event = { step: current.label + ' · ' + step.node, outcome, actual,
          expected: step.input.prompt ?? step.input.keyName }
        if (outcome !== 'passed') failure ??= event
        await record(event)
      },
    })
    signal.throwIfAborted()
    const result = run.cases[0]
    if (result?.run?.pendingOperations?.length || run.document.pendingOperations?.length) {
      return { passed: false, outcome: 'error', unsettled: true, actual: '操作已暂停，Midscene 存在尚未结束的操作。' }
    }
    if (recoveryBlock) return recoveryBlock
    if (timeout?.signal.aborted) return { passed: false, outcome: 'error', actual: timeout.signal.reason.message }
    if (failure) return { ...failure, passed: false, actual: failure.step + ' · ' + failure.actual }
    if (run.document.status !== 'success' || result?.status !== 'success') {
      throw new Error(result?.run?.executionErrors?.[0]?.message || result?.notRunReason || 'Midscene Test 执行异常。')
    }
    return { passed: true, actual: result.attempts?.length > 1 ? '重启后从头重试通过。' : 'Midscene Test 全部步骤通过。', expected: item.expected }
  } catch (error) {
    signal.throwIfAborted()
    throw error
  } finally {
    endPreparation()
    if (device) delete device.beforeDispatch
  }
}

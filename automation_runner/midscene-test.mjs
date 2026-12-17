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
  const sensor = item.policy.preparation?.sensor
  if (!sensor) return
  const grants = item.skills.filter(s => s.kind === 'overview').map(s => s.rules)
    .filter(r => r?.prepare_sensor || r?.reuse_sensor_ip)
  const bySkill = sensor.mode === 'skill'
  const authorized = grants.length && grants.every(r => (r.prepare_sensor === true) === bySkill &&
    (r.reuse_sensor_ip || '') === (sensor.ip || ''))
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
  return { ...item, native: { document, agentClass, positions, android, legacyPeer } }
}

export async function runNativeCase(agent, targetName, item, record, signal, options) {
  const { document, agentClass, positions, android, legacyPeer } = item.native
  const { onPreparation, retry } = options
  let { device, readPeers } = options
  signal.throwIfAborted()
  const config = item.policy.preparation
  if (config && (!Number.isInteger(config.max_actions) || config.max_actions < 1 || config.max_actions > 10 ||
      !Number.isInteger(config.timeout_seconds) || config.timeout_seconds < 1 || config.timeout_seconds > 600)) {
    throw new Error('前置准备次数或时限无效。')
  }
  const timeout = new AbortController()
  const execution = AbortSignal.any([signal, timeout.signal])
  let timer, current, failure, stopped, recoveryBlock
  let preparing = false
  const endPreparation = () => {
    clearTimeout(timer)
    if (preparing) {
      preparing = false
      applySkillContext(agent, targetName, android, item)
    }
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
  async function bindAttempt(restarted = false) {
    if (legacyPeer && !readPeers) throw new Error('旧版指定 IP 任务需要 Windows TCP 核验能力。')
    const mode = applySkillContext(agent, targetName, android, item)
    console.info('用例 #' + item.id + ' · Midscene Test · Skill 上下文' + mode)
    if (item.policy.page_recovery) {
      recoveryBlock = await recoverPage({ agent, device, item, record, signal: execution, onPreparation,
        checkControl: options.waitForControl, preserve: !restarted && item.native.preservePage })
      assertActive()
      if (recoveryBlock) throw new Error(recoveryBlock.actual)
    }
    if (!device) return
    let prepared = 0
    // Only task control and the configured budget. No locator, action type,
    // input value or business text is passed to the runner here.
    device.beforeDispatch = async () => {
      await options.waitForControl?.()
      assertActive()
      current.signal.throwIfAborted()
      if (current.preIndex != null && config && ++prepared > config.max_actions) {
        stopped = new Error('已达到平台设置的前置准备操作次数上限（' + config.max_actions + ' 次）。')
        throw stopped
      }
    }
  }
  try {
    await bindAttempt()
    const run = await runWorkflowDocument(document, {
      resolveNode, signal: execution,
      retry: retry ? 1 : 0,
      // Midscene owns retries unless the task was stopped or lost its session.
      isFatalError: () => Boolean(stopped || (retry && !retry.allowed())),
      async onCaseResult(attempt) {
        if (attempt.retryDecision?.decision !== 'retry') return
        endPreparation()
        assertActive()
        if (device) delete device.beforeDispatch
        const next = await retry.restart(failure)
        assertActive()
        agent = next.agent
        targetName = next.targetName
        device = next.device
        readPeers = next.readPeers
        current = failure = undefined
        await bindAttempt(true)
      },
      onStepStart({ case: info }) {
        assertActive()
        const pre = info.phase === 'beforeEach'
        if (pre && info.stepIndex === 0 && config) {
          if (config.mode === 'goal') {
            preparing = true
            applySkillContext(agent, targetName, android, item, true)
          }
          timer = setTimeout(() => timeout.abort(new Error('前置准备超时，未开始正式步骤。')), config.timeout_seconds * 1000)
          onPreparation?.(execution)
        }
        if (!pre && info.stepIndex === 0) endPreparation()
        const step = (pre ? document.lifecycle.beforeEach : document.cases[0].definition.steps)[info.stepIndex]
        const index = pre ? undefined : positions[info.stepIndex]
        const label = pre ? '前置条件 ' + (info.stepIndex + 1) : index == null ? '结束检查' : '步骤 ' + (index + 1)
        const prefix = retry ? (info.attemptIndex ? '重试 · ' : '首次 · ') : ''
        current = { input: step.input, label: prefix + label, preIndex: pre ? info.stepIndex : null }
      },
      async onStepResult(_, step) {
        if (step.status === 'not-run') return
        if (!stopped && legacyPeer && current.preIndex === legacyPeer.assertion && step.status === 'success') {
          try {
            const peers = await readPeers(current.signal)
            current.signal.throwIfAborted()
            if (peers.length !== 1 || peers[0] !== legacyPeer.ip) {
              stopped = new Error('未能核实客户端已连接指定传感器 ' + legacyPeer.ip + '，未进入正式步骤。')
            }
          } catch (err) { stopped = err }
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
      // Preserve the recorded stop when Midscene wraps it at the next node boundary.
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
  } catch (error) {
    signal.throwIfAborted()
    if (recoveryBlock) return recoveryBlock
    throw error
  } finally {
    endPreparation()
    if (device) delete device.beforeDispatch
  }
}

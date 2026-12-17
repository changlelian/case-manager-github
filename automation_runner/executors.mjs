import { chromium } from 'playwright'
import { desktopTarget, sensorPeers } from './windows.mjs'
import { checkSensor } from './sensor-setup.mjs'
import { checkSkillRules } from './skill-checks.mjs'
import { applySkillContext } from './skill-context.mjs'
import { caseReporter } from './report.mjs'
import { ElementMismatch } from './element-flow.mjs'
import { verifyEvidence } from './assertions.mjs'
import { readButtonStates } from './button-state.mjs'
import { exploreModule } from './exploration.mjs'
import { preparePreconditions } from './preparation.mjs'
import { readList } from './list-preparation.mjs'
import { listGoal, comparisonRule, compareList } from './list-goal.mjs'
import { UnsafeTap } from './guarded-tap.mjs'
import { expectedChange, settledEvidence } from './step-evidence.mjs'
import { cleanupDialog } from './dialog-cleanup.mjs'
import { GuardStop, StepGuard } from './step-guard.mjs'
import { readYamlCase, runYamlActions } from './midscene-yaml.mjs'
import { readNativeCase, runNativeCase } from './midscene-test.mjs'

function simulatorData(testCase) {
  let data
  try {
    data = JSON.parse(testCase.test_data)
  } catch {
    throw new Error('端口模拟器需要 JSON 测试数据，包含 port 和期望的 expected.saved。')
  }
  if (!Number.isSafeInteger(data?.port) || typeof data.expected?.saved !== 'boolean'
    || (data.expected.saved && !Number.isSafeInteger(data.expected.port))) {
    throw new Error('端口模拟器缺少 port、expected.saved 或预期读回端口。')
  }
  return data
}

export async function createSimulator(config) {
  const browser = await chromium.launch({ executablePath: config.chromiumPath || undefined })
  const context = await browser.newContext({ viewport: { width: 1000, height: 700 } })
  await context.route(/^https?:/, route => route.abort())
  const page = await context.newPage()
  page.setDefaultTimeout(5000)
  const url = new URL('./port-simulator.html', import.meta.url)
  url.searchParams.set('version', config.softwareVersion)
  const screenshot = () => page.screenshot({ type: 'jpeg', quality: 75 })
  return {
    screenshot,
    close: () => browser.close(),
    async verify(task) {
      await page.goto(url.href)
      if (await page.locator('#version').textContent() !== task.version_name) throw new Error('模拟器版本与任务版本不一致。')
    },
    async execute(testCase, record, signal) {
      const { port, expected } = simulatorData(testCase)
      await page.goto(url.href)
      signal.throwIfAborted()
      await page.locator('#port').fill(String(port))
      signal.throwIfAborted()
      await page.getByRole('button', { name: '保存', exact: true }).click()
      const status = page.getByRole('status')
      const saved = await status.getAttribute('data-saved') === 'true'
      const feedback = await status.innerText()
      await record({ step: '提交端口配置', actual: feedback, screenshot: await screenshot() })
      signal.throwIfAborted()
      let actual = feedback
      let passed = saved === expected.saved
      if (expected.saved && saved) {
        await page.getByRole('button', { name: '重新打开配置', exact: true }).click()
        const readback = await page.locator('#port').inputValue()
        actual = `读回端口 ${readback}`
        passed = readback === String(expected.port)
      }
      return { passed, actual, expected: expected.saved ? `读回端口 ${expected.port}` : '拒绝保存' }
    },
  }
}

export class StepTimeoutError extends Error {
  constructor(number, seconds, step) {
    super(`第 ${number} 步执行超时（${seconds} 秒）。请拆分操作或调整自动化单步超时。\n${step.slice(0, 120)}`)
    this.name = 'StepTimeoutError'
    this.number = number
  }
}

async function runStep(env, testCase, step, expected, number, seconds, flow) {
  const { signal, device, agent } = env
  const deadline = seconds == null ? null : new AbortController()
  const abortSignal = deadline ? AbortSignal.any([signal, deadline.signal]) : signal
  const timer = deadline && setTimeout(() => deadline.abort(new StepTimeoutError(number, seconds, step)), seconds * 1000)
  const guard = new StepGuard({ ...env, signal: abortSignal }, testCase, step, expected)
  const nodes = testCase.yamlFlows?.[number - 1]
  const typed = nodes && !nodes[0].aiAct
  if (nodes) guard.route = nodes.every(n => n.aiTap) ? nodes.map(n => n.aiTap) : undefined
  if (device) device.guardAction = guard.before.bind(guard)
  try {
    const perform = async (instruction, cursor = 0) => {
      abortSignal.throwIfAborted()
      if (typed) return runYamlActions(nodes, guard, cursor)
      if (nodes) instruction = nodes[0].aiAct
      // For literal paths, request one located tap at a time. The model never
      // gets to plan a follow-up after the final target. Skip a replayed prefix.
      if (guard.route && device?.guardsActions && agent.callActionInActionSpace) {
        return guard.runRoute()
      }
      const conditions = testCase.connected
        ? testCase.preconditions.replace(testCase.connected.quote, '目标传感器已核对连接，无需重复连接。')
        : testCase.preconditions
      const prompt = `前置条件：${conditions}\n测试数据：${testCase.test_data}\n当前操作：${instruction}`
      return agent.aiAct(prompt, { abortSignal })
    }
    const action = flow ? await flow.run(number - 1, step, device, agent, abortSignal, perform, nodes) : await perform(step)
    abortSignal.throwIfAborted()
    if (guard.stop) throw guard.stop
    if (nodes?.[0].aiAct && !guard.history.length &&
        /^(?:(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*)?(?:点击|单击|双击|长按|输入|填写|粘贴|按下|滑动|拖动)/.test(step.trim())) {
      throw new GuardStop('本步要求的界面操作没有执行记录，无法继续。')
    }
    if (guard.route && (guard.history.length || device?.guardsActions) && guard.history.length !== guard.route.length) {
      throw new GuardStop('未完成本步骤指定的点击顺序。')
    }
    return action
  } catch (error) {
    // Midscene may wrap the original abort reason while waiting for the model.
    abortSignal.throwIfAborted()
    if (!typed && guard.reached && guard.stop instanceof GuardStop) return guard.stop.message
    throw guard.stop ?? error
  } finally {
    clearTimeout(timer)
    if (device) delete device.guardAction
  }
}

export async function executeDesktopCase(agent, targetName, testCase, record, signal, options = {}) {
  if (testCase.yaml_format) {
    const item = testCase.native ? testCase : await readNativeCase(testCase, Boolean(options.checkAndroidApp))
    return runNativeCase(agent, targetName, item, record, signal, options)
  }
  if (testCase.midscene_yaml && !testCase.yamlFlows) testCase = readYamlCase(testCase, Boolean(options.checkAndroidApp))
  const session = {}
  let result
  try {
    result = await runDesktopCase(agent, targetName, testCase, record, signal, session, options)
  } catch (error) {
    signal.throwIfAborted()
    if (!session.start || error instanceof StepTimeoutError) throw error
    result = { passed: false, outcome: 'error', actual: error.message, expected: testCase.expected }
  }
  if (result.passed || result.unsettled || !session.start) return result
  return cleanupDialog(session, result, record)
}

async function runDesktopCase(agent, targetName, testCase, record, signal, session,
  { checkAndroidApp, checkWindow, capture, readPeers, stepTimeoutSeconds, flow, device, onPreparation } = {}) {
  if (stepTimeoutSeconds != null &&
      (!Number.isInteger(stepTimeoutSeconds) || stepTimeoutSeconds < 1 || stepTimeoutSeconds > 3600)) {
    throw new Error('自动化单步超时需为 1 到 3600 秒的整数。')
  }
  const policy = testCase.policy ?? {}
  const steps = testCase.actions ?? testCase.steps.split(/\r?\n/).map(line => line.trim()).filter(Boolean)
  const perStep = policy.verification === 'step'
  const setup = policy.sensor_setup
  if (setup && (checkAndroidApp || !Number.isInteger(setup.first) || !Number.isInteger(setup.last) ||
      setup.first < 1 || setup.last < setup.first || setup.last >= steps.length)) {
    throw new Error('传感器准备步骤无效，请检查执行计划和 Windows 执行节点。')
  }
  if (!steps.length || !testCase.expected.trim()) throw new Error('缺少测试步骤或预期结果。')
  if (steps.length > 12) throw new Error('单条用例最多支持 12 个步骤。')
  if (perStep && (testCase.assertions?.length !== steps.length || testCase.assertions.some(text => !text.trim()))) {
    throw new Error('步骤和预期未逐行对应。')
  }
  if (policy.check_preconditions && !testCase.preconditions.trim()) throw new Error('缺少用例前置条件。')
  signal.throwIfAborted()
  const mode = applySkillContext(agent, targetName, Boolean(checkAndroidApp), testCase)
  if (testCase.id) console.info(`用例 #${testCase.id} · Skill 上下文${mode}`)
  const check = async prompt => {
    signal.throwIfAborted()
    const matches = await agent.aiBoolean(prompt)
    signal.throwIfAborted()
    return matches === true
  }
  const state = {}
  const env = { agent, capture, check: checkAndroidApp || checkWindow, device, signal, onPreparation,
    readPeers: checkAndroidApp ? undefined : readPeers }
  if (policy.preparation) {
    const failure = await preparePreconditions(env, testCase, steps, record, state)
    if (failure) return failure
    if (state.connected) testCase = { ...testCase, connected: state.connected }
  }
  for (const [field, step] of [['ready_condition', '技能执行前检查'], ['forbidden_actions', '技能禁止操作检查']]) {
    if (field === 'ready_condition' && policy.preparation) continue
    const checked = await checkSkillRules(agent, testCase, field, steps, signal)
    if (!checked) continue
    await record({ step, ...checked, outcome: checked.passed ? 'passed' : 'error' })
    if (!checked.passed) throw new Error(`${step}未通过，未操作软件。${checked.actual}`)
  }
  const frames = []
  async function verify(expected, evidence) {
    if (!state.before) return verifyEvidence(agent, expected, evidence, signal)
    const listEvidence = { before: state.before }
    const comparison = comparisonRule(expected)
    if (comparison) {
      // Only inspect a list already opened by the case. Do not turn an assertion
      // into a second attempt at the action being tested.
      const readSignal = stepTimeoutSeconds == null ? signal :
        AbortSignal.any([signal, AbortSignal.timeout(stepTimeoutSeconds * 1000)])
      try {
        const gate = await checkSkillRules(agent, testCase, 'forbidden_actions',
          ['仅读取已展开的列表并在列表内滚动核对原始清单，不选择或修改记录。'], readSignal)
        if (gate && !gate.passed) throw new UnsafeTap(gate.actual)
        const { snapshot } = await readList({ ...env, signal: readSignal }, testCase, listGoal(testCase),
          record, { scrolls: 0 }, '断言')
        listEvidence.after = snapshot
        const diff = compareList(state.before, snapshot)
        const actual = '操作前 ' + diff.before + ' 项，操作后 ' + diff.after + ' 项。' +
          (diff.same ? '名称清单一致。' : '新增 ' + (diff.added.join('、') || '无') + '，减少 ' + (diff.removed.join('、') || '无'))
        const mismatch = (comparison.same && !diff.same) ||
          (comparison.delta !== undefined && diff.after !== diff.before + comparison.delta)
        const event = { expected, actual, outcome: mismatch ? 'failed' : 'passed', screenshot: await capture() }
        await record({ ...event, step: '断言 · 清单对比' })
        if (mismatch) return { ...event, passed: false }
      } catch (error) {
        signal.throwIfAborted()
        if (!(error instanceof UnsafeTap) && !readSignal.aborted) throw error
        return { passed: false, outcome: 'uncertain', actual: '无法核对操作后清单。' + error.message,
          expected, screenshot: evidence.at(-1).image }
      }
    }
    return verifyEvidence(agent, expected, evidence, signal, listEvidence)
  }
  let result
  let reuse
  for (const [index, step] of steps.entries()) {
    const number = index + 1
    const label = '步骤 ' + number + ' · ' + step
    if (setup && number === setup.first) {
      const state = await checkSensor({ agent, ip: setup.ip, image: await capture(), readPeers, signal })
      await record(state)
      signal.throwIfAborted()
      if (!state.passed) return state
      if (state.connected) reuse = state
    }
    // Keep the original numbering and assertions. Evidence of state never implies a click.
    const skipped = reuse && number <= setup.last
    let image, action, waitNote = ''
    if (skipped) {
      image = reuse.screenshot
      action = reuse.actual
    } else {
      if (checkAndroidApp) {
        await checkAndroidApp()
        signal.throwIfAborted()
      } else if (checkWindow) {
        await checkWindow()
      } else if (!await check(`执行器已绑定「${targetName}」。截图仅含应用内容，不含系统标题栏。当前是否为该软件界面或其对话框？无需核对标题文字。`)) {
        throw new Error('目标窗口已切换，执行已停止。')
      }
      const expected = perStep ? testCase.assertions[index] : steps.length === 1 ? testCase.expected : ''
      const change = expectedChange(step, expected)
      const needStart = !session.start && device && env.check
      const before = change || needStart ? await capture?.() : undefined
      if (before && device && env.check && !session.start) {
        session.start = { image: before, time: Date.now() }
        session.env = env
        session.testCase = testCase
      }
      session.step = number
      signal.throwIfAborted()
      try {
        action = await runStep(env, testCase, step, expected, number, stepTimeoutSeconds, flow)
      } catch (error) {
        signal.throwIfAborted()
        const paused = error instanceof GuardStop
        if (capture || error instanceof ElementMismatch) {
          let screenshot
          try { screenshot = await capture?.() } catch { signal.throwIfAborted() }
          const failure = { outcome: paused ? 'uncertain' : 'error', expected, screenshot,
            actual: paused ? '操作已暂停。' + error.message : error.message }
          await record({ step: label, ...failure, ...flow?.stepFeedback(number, false) })
          if (paused) return { ...failure, passed: false, unsettled: true, actual: '第 ' + number + ' 步 · ' + failure.actual }
        }
        throw error
      }
      signal.throwIfAborted()
      if (checkAndroidApp) await checkAndroidApp()
      signal.throwIfAborted()
      const settled = await settledEvidence(env, { before, change, step })
      image = settled.image
      signal.throwIfAborted()
      if (!settled.stable) {
        const failure = { outcome: 'uncertain', actual: '等待界面稳定超时（5 秒），未使用变化中的截图断言。',
          expected: perStep ? testCase.assertions[index] : testCase.expected, screenshot: image }
        await record({ step: label, ...failure, ...flow?.stepFeedback(number, false) })
        return { ...failure, passed: false, actual: '第 ' + number + ' 步 · ' + failure.actual }
      }
      if (settled.timedOut) waitNote = '等待界面切换超时（5 秒），使用最后的稳定画面核对。'
      if (flow?.controlHits?.length && image) {
        await agent.recordToReport('复用元素 · 控件属性 · ' + flow.controlHits.join('、'),
          { screenshotBase64: 'data:image/jpeg;base64,' + image.toString('base64') })
      }
    }
    const expected = perStep ? testCase.assertions[index] : testCase.expected
    const frame = { number, action: skipped ? '复用连接，未执行本步点击' : step, image, time: Date.now(),
      buttons: skipped ? undefined : await readButtonStates(device, expected, signal) }
    if (perStep) {
      result = await verify(expected, [frame])
      // Comparing lists may move a scroll position. Never replay that operation
      // or replace evidence for an explicitly reused connection.
      if (result.outcome === 'uncertain' && device?.guardsActions && !skipped &&
          !(state.before && comparisonRule(expected))) {
        await env.check?.()
        const fresh = await settledEvidence(env)
        if (fresh.stable) {
          const retry = await verify(expected, [{ ...frame, image: fresh.image, time: Date.now(),
            buttons: await readButtonStates(device, expected, signal) }])
          result = { ...retry, actual: '首次核对无法确认，重新截图复核。' + retry.actual }
        }
      }
      if (waitNote) result.actual = waitNote + result.actual
      const noted = skipped || action?.startsWith?.('复用元素') || action?.startsWith?.('元素未匹配') || action?.includes('拦截额外操作')
      await record({ step: label, ...result, actual: noted ? action + ' ' + result.actual : result.actual,
        ...flow?.stepFeedback(number, result.passed) })
      if (!result.passed) return { ...result, actual: `第 ${number} 步 · ${result.actual}` }
    } else {
      frames.push(frame)
      await record({ step: label, actual: waitNote + (action || '操作已完成'), screenshot: image,
        ...flow?.stepFeedback(number) })
    }
    signal.throwIfAborted()
    if (!skipped && setup && number === setup.last) {
      const state = await checkSensor({ agent, ip: setup.ip, image, readPeers, signal, afterConnect: true })
      await record(state)
      signal.throwIfAborted()
      if (!state.passed) return state
    }
  }
  if (!perStep) result = await verify(testCase.expected, frames)
  if (result.passed && policy.completion_condition?.length) {
    const end = await checkSkillRules(agent, testCase, 'completion_condition', steps, signal)
    await record({ step: '技能结束检查', ...end, outcome: end.passed ? 'passed' : 'failed' })
    if (!end.passed) return { passed: false, actual: end.actual, expected: end.expected }
  }
  return perStep ? { ...result, actual: `已逐步验证 ${steps.length} 个步骤`, expected: testCase.expected } : result
}

export async function verifyDesktop(agent, targetName, readyCondition, hasSensorSetup = false) {
  const condition = readyCondition?.trim() || '软件主窗口已打开，界面加载完成，没有阻塞操作的弹窗。'
  const note = hasSensorSetup
    ? '计划中已有传感器连接准备步骤。除非就绪条件要求已连接或出图，否则通讯断开、NO IMAGE SIGNAL 或工件库为空不代表客户端未就绪。'
    : ''
  const matches = await agent.aiBoolean(`执行器已绑定「${targetName}」窗口，截图仅含应用内容，无需核对标题文字。${note}请检查界面是否满足以下就绪条件：${condition}`)
  if (!matches) throw new Error(`目标窗口「${targetName}」或界面就绪条件未通过预检。请检查窗口是否已加载完成及是否有阻塞弹窗。`)
}

export async function createDesktop(config, modelOptions = {}) {
  const { ComputerAgent } = await import('@midscene/computer')
  const { WindowDevice } = await import('./window-device.mjs')
  const device = new WindowDevice(config)
  const agent = new ComputerAgent(device, modelOptions)
  let targetName
  return {
    takeReport: caseReporter(agent),
    screenshot: () => device.evidence(),
    async close() {
      try { await agent.destroy() } finally { await device.destroy() }
    },
    async verify(task) {
      targetName = await desktopTarget(config)
      if (task?.cases?.length && task.cases.every(c => c.yaml_format)) {
        await device.checkWindow()
        if (config.readyCondition) await agent.aiWaitFor(config.readyCondition)
        return
      }
      // Chromium may expose only the window panes on the first UIA request.
      // Start the provider before the visual preflight so action 1 can learn too.
      if (config.elementReuse !== false) await device.controls()
      await verifyDesktop(agent, targetName, config.readyCondition, task?.cases?.some(c => c.policy?.sensor_setup))
    },
    async explore(testCase, spec, record, signal, checkControl, library) {
      device.signal = signal
      return exploreModule({ agent, device, checkControl, signal, library, check: () => device.checkWindow(),
        capture: () => device.evidence() }, testCase, spec, record)
    },
    async execute(testCase, record, signal, flow, onPreparation) {
      device.signal = signal
      return executeDesktopCase(agent, targetName, testCase, record, signal, {
        capture: () => device.evidence(), device, flow, onPreparation,
        checkWindow: () => device.checkWindow(),
        readPeers: async (active = signal) => sensorPeers(await device.processId(), active),
      })
    },
  }
}

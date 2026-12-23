import { readFile } from 'node:fs/promises'
import { hostname } from 'node:os'
import { pathToFileURL } from 'node:url'
import { setTimeout as sleep } from 'node:timers/promises'
import { runScript, scriptProject, scriptCommit } from './script-engine.mjs'
import { createDesktop, createSimulator, StepTimeoutError } from './executors.mjs'
import { taskCases } from './skill-context.mjs'
import { nativeFormat, readNativeCase } from './midscene-test.mjs'
import { restartWithMidscene } from './midscene-restart.mjs'
import { joinAttempts } from './report.mjs'
import { explorationSchedule } from './exploration.mjs'
import { platformModelOptions } from './platform-model.mjs'
import { retryPlatform, transportCode } from './platform-retry.mjs'
import { startWindowsApp, validateWindowsLaunch } from './windows.mjs'

const { version } = JSON.parse(await readFile(new URL('./package.json', import.meta.url), 'utf8'))
const runnerVersion = version
const token = process.env.AUTOMATION_NODE_TOKEN
const configPath = process.argv[2]
const exit = new AbortController()

function requiredId(value) {
  return Number.isSafeInteger(value) && value > 0
}

export function platformApi(commandUrl, configUrl) {
  // The command exchanges its ticket on this platform. Keep the session on the same origin.
  const platform = new URL(commandUrl || configUrl)
  if (!['http:', 'https:'].includes(platform.protocol) || platform.username || platform.password) {
    throw new Error('平台地址需为 HTTP 或 HTTPS 地址。')
  }
  return new URL('/api/automation/', platform)
}

async function loadConfig() {
  const commandUrl = process.env.AUTOMATION_PLATFORM_URL
  if (configPath === '--android') {
    if (!token || !commandUrl) {
      throw new Error('请在平台服务器配置 AUTOMATION_PLATFORM_URL 和 AUTOMATION_NODE_TOKEN。')
    }
    return { api: platformApi(commandUrl), engine: 'midscene-android' }
  }
  if (!configPath || !token) throw new Error('请指定节点配置文件，并设置 AUTOMATION_NODE_TOKEN。')
  const config = JSON.parse((await readFile(configPath, 'utf8')).replace(/^\uFEFF/, ''))
  return parseRunnerConfig(config, commandUrl)
}

export function parseRunnerConfig(raw, commandUrl) {
  // v1.30 and earlier saved the case version locally. Each claim now supplies its own.
  const { version, softwareVersion, ...config } = raw
  if (!requiredId(config.project)) throw new Error('配置中需指定项目 ID。')
  if (!['simulator', 'midscene-desktop'].includes(config.engine)) throw new Error('请选择 simulator 或 midscene-desktop 执行模式。')
  if (config.engine === 'midscene-desktop' && !config.windowsLaunch && !config.targetName?.trim()) {
    throw new Error('手动启动模式需配置目标窗口名称。')
  }
  validateWindowsLaunch(config)
  if (config.windowsLaunch && process.platform !== 'win32') throw new Error('请在 Windows 测试主机上运行桌面执行器。')
  return { ...config, api: platformApi(commandUrl, config.platformUrl) }
}

async function request(config, path, body, { timeoutMs = 10000, signal, reportLease } = {}) {
  const deadline = AbortSignal.timeout(timeoutMs)
  const response = await fetch(new URL(path, config.api), {
    method: body === undefined ? 'GET' : 'POST', redirect: 'error',
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
    headers: { Authorization: `Bearer ${config.nodeToken ?? token}`, ...(reportLease
      ? { 'Content-Type': 'application/gzip', 'X-Task-Lease': reportLease }
      : { 'Content-Type': 'application/json' }) },
    body: reportLease ? body : JSON.stringify(body),
  })
  if (response.status === 204) return null
  if (!response.ok) {
    if (path.endsWith('/vision/')) {
      const data = await response.json().catch(() => null)
      if ([400, 413].includes(response.status) && typeof data?.detail === 'string') {
        throw Object.assign(new Error(data.detail.slice(0, 200)), { status: response.status, retryable: data.retryable })
      }
      if ([404, 409].includes(response.status)) {
        throw Object.assign(new Error('用例已停止或模型调用权限已过期。'), { status: response.status })
      }
      throw Object.assign(new Error(`平台视觉模型请求失败（HTTP ${response.status}）`), { status: response.status })
    }
    const mismatch = response.status === 400 && config.engine === 'midscene-desktop' &&
      ['heartbeat/', 'worker/claim/'].includes(path)
    const error = new Error(mismatch ? '请检查 Windows 节点、所属项目和启动路径，重新下载配置后重启桌面执行器。'
      : `平台请求失败（HTTP ${response.status}）`)
    error.status = response.status
    throw error
  }
  return response.json()
}

function modelRetryReason(error) {
  if (error.status === 400) {
    if (typeof error.retryable === 'boolean') return error.retryable ? error.message : ''
    // Older platforms lack the flag. Only retry unambiguous transient errors.
    return /单次请求超时|无法连接视觉模型服务|视觉模型调用失败（HTTP (?:408|5\d\d)）/.test(error.message)
      ? error.message : ''
  }
  if (error.status === 429 || error.status >= 500) return 'HTTP ' + error.status
  if (error.code === 'AI_CALL_HARD_TIMEOUT') return '模型请求超时'
  return transportCode(error)
}

export async function runTask(config, task, services = {}) {
  const send = services.request ?? request
  const strategy = task.failure_strategy ?? 'continue'
  const android = config.engine === 'midscene-android'
  const androidTarget = config.target
  let executor
  let app
  let sequence = 0
  let polling
  let activeCase
  let explorationSignal
  let preparationSignal
  const stop = new AbortController()
  const signal = AbortSignal.any([stop.signal, exit.signal])
  const recoveries = []
  const onRecovered = message => recoveries.push(message)
  const taskLabel = `任务 #${task.id} · `
  const labels = { poll: '查询任务状态', start_case: '登记当前用例', event: '回传执行日志', finish: '回传结束状态' }
  const update = (operation, data = {}) => {
    const body = { lease: task.lease, operation, ...data }
    // Finish must still reach the server after a manual stop.
    const control = operation === 'finish' ? undefined : signal
    return retryPlatform(taskLabel + labels[operation],
      () => send(config, `worker/tasks/${task.id}/`, body, { signal: control }),
      { signal: control, onRecovered })
  }
  const applyControl = result => {
    if (result.status === 'cancelling') stop.abort(new Error('已手动停止任务'))
    signal.throwIfAborted()
    if (activeCase && result.stop_case_id === activeCase.id) {
      activeCase.controller.abort(new Error('已手动停止当前用例'))
    }
  }
  // A foreground check and the timer share the same poll and reconnect budget.
  const checkControl = () => polling ??= update('poll').then(applyControl)
    .catch(error => { stop.abort(error); throw error })
    .finally(() => { polling = undefined })
  const timer = setInterval(async () => {
    if (!polling && !signal.aborted) await checkControl().catch(() => {})
  }, 1500)
  const sendEvent = async (data, caseId = null) => {
    signal.throwIfAborted()
    const payload = { ...data, sequence: ++sequence, case_id: caseId, step: Array.from(data.step).slice(0, 120).join(''),
      actual: String(data.actual ?? '').slice(0, 12000), expected: String(data.expected ?? '').slice(0, 12000),
      outcome: data.outcome ?? 'passed', screenshot: data.screenshot?.length <= 500_000 ? data.screenshot.toString('base64') : '' }
    const result = await update('event', { event: payload }).catch(error => {
      // An operation may already have happened. Do not retry the case if
      // the platform could not acknowledge its evidence.
      stop.abort(error)
      throw error
    })
    applyControl(result)
    return result
  }
  // Serialize recovery notes with step events so an acknowledgement lost in transit
  // can be retried with the same sequence and never count as another case result.
  const flushRecoveries = async () => {
    if (recoveries.length) await sendEvent({ step: '通信恢复', actual: recoveries.splice(0).join('\n') })
  }
  const event = async (data, caseId) => {
    await flushRecoveries()
    return sendEvent(data, caseId)
  }
  let lastFrame
  const screenshot = async () => {
    const image = await executor?.screenshot().catch(() => undefined)
    if (image?.length) lastFrame = image
    return image
  }
  const saveReport = async (caseId, result, image) => {
    try {
      const last = await executor?.takeReport?.(result, image)
      const data = await joinAttempts(activeCase?.firstReport, last)
      if (!data) return
      const upload = () => send(config, `worker/tasks/${task.id}/report/${caseId}/`, data,
        { timeoutMs: 30000, reportLease: task.lease, signal: exit.signal })
      await retryPlatform(taskLabel + '回传测试报告', upload, { retries: 1, signal: exit.signal, onRecovered })
    } catch (error) {
      console.warn(`任务 #${task.id} 用例 #${caseId} 原生报告未回传，保留执行日志：`, error.message)
    }
  }
  let message = ''
  let requiresReview = false
  let modelFailure
  let preparationModelTimeout = false
  try {
    await checkControl()
    if (!['continue', 'restart', 'retry', 'stop'].includes(strategy)) throw new Error('无法识别用例失败处理策略。')
    if (['restart', 'retry'].includes(strategy) && !android && !config.windowsLaunch) throw new Error('重启软件需要配置 Windows 软件启动路径。')
    const snapshots = taskCases(task)
    const cases = []
    for (const snapshot of snapshots) {
      cases.push(snapshot.script || config.engine === 'simulator' ? snapshot :
        await readNativeCase(snapshot, config.engine === 'midscene-android'))
    }
    const moduleFinished = explorationSchedule(cases, task.explorations)
    let modelOptions
    async function ensureModel() {
      if (config.engine === 'simulator' || modelOptions) return
      modelOptions = platformModelOptions(task.vision_model, async (completion, modelSignal, timeoutMs) => {
        // A rejected credential/configuration must not be sent again by an SDK retry.
        if (modelFailure && !modelRetryReason(modelFailure)) throw modelFailure
        modelFailure = undefined
        preparationModelTimeout = false
        const executionSignal = preparationSignal ?? explorationSignal ?? activeCase?.signal ?? signal
        executionSignal.throwIfAborted()
        // request() creates a fresh HTTP deadline for each attempt. Never outlive the workflow.
        const requestSignal = modelSignal ? AbortSignal.any([executionSignal, modelSignal]) : executionSignal
        try {
          if (polling) await checkControl()
          const body = { lease: task.lease, completion }
          return await retryPlatform(taskLabel + '平台视觉模型请求',
            () => send(config, `worker/tasks/${task.id}/vision/`, body, { timeoutMs, signal: requestSignal }),
            { signal: requestSignal, retries: Infinity, classify: modelRetryReason, beforeRetry: checkControl,
              onRetry: actual => event({ step: '模型通信重试', actual }), onRecovered })
        } catch (error) {
          if (error.status === 409) await checkControl()
          executionSignal.throwIfAborted()
          if (modelSignal?.reason instanceof StepTimeoutError) throw modelSignal.reason
          if (explorationSignal) {
            if (!modelRetryReason(error)) modelFailure = error
            throw error
          }
          // Track preparation timeouts separately for the next-case policy.
          if (preparationSignal && error.retryable !== false && (error.name === 'TimeoutError' || error.code === 'AI_CALL_HARD_TIMEOUT' ||
              error.message.includes('单次请求超时'))) {
            preparationModelTimeout = true
            throw new Error('前置准备视觉模型请求超时，未开始正式测试。', { cause: error })
          }
          modelFailure = error.name === 'TimeoutError' || error.code === 'AI_CALL_HARD_TIMEOUT'
            ? Object.assign(new Error(`平台视觉模型单次请求超时（执行器等待 ${timeoutMs / 1000} 秒）。请检查模型服务。`),
              { code: 'AI_CALL_HARD_TIMEOUT' })
            : error
          throw modelFailure
        }
      })
      await event({ step: '加载平台模型', actual: `${task.vision_model.name} · ${task.vision_model.family}` })
    }
    async function openSession(restarting = false, sessionSignal = signal, fromScript = false) {
      await checkControl()
      sessionSignal.throwIfAborted()
      await ensureModel()
      sessionSignal.throwIfAborted()
      lastFrame = undefined
      if (android) {
        const createAndroid = services.createAndroid ?? (await import('./android.mjs')).createAndroid
        executor = await createAndroid(androidTarget, undefined, modelOptions, {
          signal: () => preparationSignal ?? explorationSignal ?? activeCase?.signal ?? signal,
          note: (step, actual) => event({ step, actual }, activeCase?.id),
        })
        await executor.verify(task, sessionSignal)
        if (!restarting) await event({ step: '启动 Android App', actual: `${androidTarget.package} 已进入前台`, screenshot: await screenshot() })
        return
      }
      const launch = services.startWindowsApp ?? startWindowsApp
      const launchTask = fromScript ? { ...task, failure_strategy: 'restart' } : task
      app = await launch(config, launchTask, sessionSignal)
      // A script may already have shut down its client. Otherwise close only the captured instance.
      if (fromScript && app?.reused) {
        await checkControl()
        sessionSignal.throwIfAborted()
        await app.closeForRestart()
        app = undefined
        await checkControl()
        sessionSignal.throwIfAborted()
        app = await launch(config, launchTask, sessionSignal)
      }
      if (fromScript && !app) throw new Error('未能启动配置的 Windows 软件。')
      if (restarting && app?.reused) throw new Error('检测到另一个运行实例，未能确认软件已重新启动。')
      if (app && !restarting) {
        await event({ step: app.reused ? '复用已运行的软件' : '启动 Windows 软件', actual: config.windowsLaunch.path })
      }
      await checkControl()
      sessionSignal.throwIfAborted()
      executor = config.engine === 'simulator' ? await createSimulator(config) :
        await (services.createDesktop ?? createDesktop)(config, modelOptions)
      await executor.verify(task)
      if (!restarting) {
        const target = config.engine === 'simulator' ? `模拟器 · ${task.version_name}` : config.windowsLaunch?.path || config.targetName
        await event({ step: '检查软件与环境', actual: `已连接 ${target}，界面已就绪`, screenshot: await screenshot() })
      }
    }
    async function restartFor(item, next, image, restartSignal) {
      const reason = item.id === next.id ? '从前置条件和第 1 步重试本条用例' : `执行 #${next.id} 的前置条件`
      await event({ step: '准备重启软件', actual: `Midscene 重启后将${reason}。` }, item.id)
      restartSignal.throwIfAborted()
      try {
        const steps = await restartWithMidscene({
          packageName: android ? androidTarget.package : undefined, image: image ?? lastFrame, signal: restartSignal,
          async close() {
            await checkControl()
            restartSignal.throwIfAborted()
            if (android) await executor.closeForRestart(restartSignal)
            const old = executor
            executor = undefined
            await old.close()
            if (!android) {
              await checkControl()
              restartSignal.throwIfAborted()
              await app.closeForRestart()
              app = undefined
            }
          },
          launch: () => openSession(true, restartSignal),
        })
        await checkControl()
        restartSignal.throwIfAborted()
        const session = item.id === next.id ? await executor.nativeSession(restartSignal) : undefined
        await event({ step: '重启软件完成', actual: `Midscene ${steps.join(' → ')}，应用已就绪，即将${reason}。`,
          screenshot: await screenshot() }, item.id)
        return session
      } catch (error) {
        signal.throwIfAborted()
        requiresReview = true
        message = '软件重启失败，已停止后续执行。' + error.message
        await event({ step: '重启软件失败', outcome: 'error', actual: message }, item.id)
        throw error
      }
    }
    if (!cases[0]?.script) await openSession()
    for (const [index, testCase] of cases.entries()) {
      signal.throwIfAborted()
      if (testCase.script && executor) {
        await executor.close()
        if (testCase.script.ai_fallback && app?.closeForRestart) await app.closeForRestart()
        else await app?.close?.()
        executor = app = lastFrame = undefined
      } else if (!testCase.script && !executor) {
        await openSession()
      }
      preparationModelTimeout = false
      modelFailure = undefined
      const controller = new AbortController()
      const caseSignal = AbortSignal.any([signal, controller.signal])
      activeCase = { id: testCase.id, controller, signal: caseSignal }
      applyControl(await update('start_case', { case_id: testCase.id }))
      let result
      let takeover = false
      const retry = strategy === 'retry' ? {
        allowed: () => !caseSignal.aborted && (!modelFailure || !!modelRetryReason(modelFailure)),
        async restart(failure) {
          await checkControl()
          caseSignal.throwIfAborted()
          const image = await screenshot()
          const first = { outcome: failure?.outcome ?? 'error', expected: failure?.expected,
            actual: failure?.actual ?? modelFailure?.message }
          await event({ ...first, step: '首次执行结果', screenshot: image }, testCase.id)
          caseSignal.throwIfAborted()
          try {
            activeCase.firstReport = await executor.takeReport?.(first, image)
          } catch (error) {
            console.warn('首次执行报告生成失败，保留执行日志。', error.message)
          }
          modelFailure = undefined
          preparationModelTimeout = false
          return restartFor(testCase, testCase, image, caseSignal)
        },
      } : undefined
      try {
        caseSignal.throwIfAborted()
        if (testCase.script) {
          await event({ step: '执行仓库脚本', actual: testCase.script.key + ' · ' + testCase.script.commit.slice(0, 8) +
            ' · ' + testCase.script.file }, testCase.id)
        }
        let checked
        let aiCase = testCase
        if (testCase.script) {
          caseSignal.throwIfAborted()
          try {
            checked = await (services.runScript ?? runScript)(config, testCase.script, caseSignal,
              row => event(row, testCase.id))
          } catch (error) {
            caseSignal.throwIfAborted()
            if (!testCase.script.ai_fallback) throw error
            checked = { outcome: 'error', actual: error.message }
          }
          caseSignal.throwIfAborted()
          if (testCase.script.ai_fallback && ['failed', 'error', 'blocked', 'uncertain'].includes(checked.outcome)) {
            await event({ ...checked, step: '传统脚本执行结果', is_result: false }, testCase.id)
            await checkControl()
            caseSignal.throwIfAborted()
            const { script, ...snapshot } = testCase
            aiCase = await readNativeCase(snapshot, false)
            await ensureModel()
            caseSignal.throwIfAborted()
            await event({ step: '准备重启软件', actual: '传统脚本未通过，重启后由 AI 从前置条件开始执行。' }, testCase.id)
            caseSignal.throwIfAborted()
            try {
              await openSession(true, caseSignal, true)
              await checkControl()
              caseSignal.throwIfAborted()
            } catch (error) {
              caseSignal.throwIfAborted()
              requiresReview = true
              message = '软件重启或就绪检查失败，未执行 AI 用例。' + error.message
              await event({ step: '重启软件失败', outcome: 'error', actual: message }, testCase.id)
              throw error
            }
            takeover = true
            await event({ step: '重启软件完成', actual: '软件已就绪，AI 接管本条用例。', screenshot: await screenshot() }, testCase.id)
          }
        }
        if (!testCase.script || takeover) {
          caseSignal.throwIfAborted()
          checked = await executor.execute(aiCase, async data => {
            caseSignal.throwIfAborted()
            await event({ ...data, screenshot: data.screenshot ?? await screenshot() }, testCase.id)
            caseSignal.throwIfAborted()
          }, caseSignal, value => { preparationSignal = value }, retry, () => polling)
        }
        caseSignal.throwIfAborted()
        result = { ...checked, outcome: checked.outcome ?? (checked.passed ? 'passed' : 'failed') }
      } catch (error) {
        signal.throwIfAborted()
        if (error instanceof StepTimeoutError) throw error
        if (modelFailure) throw modelFailure
        result = controller.signal.aborted
          ? { outcome: 'stopped', actual: '已手动停止当前用例' }
          : { outcome: 'error', actual: message || error.message, expected: testCase.expected }
      }
      const image = caseSignal.aborted ? undefined : result.screenshot ?? await screenshot()
      const { unsettled, ...verdict } = result
      if (takeover) verdict.actual = 'AI 接管 · ' + (verdict.actual || verdict.outcome)
      const receipt = await event({ ...verdict, step: '用例结果', is_result: true, screenshot: image }, testCase.id)
      // The server may have recorded a manual stop during the final screenshot.
      const outcome = receipt.case_outcome ?? result.outcome
      await saveReport(testCase.id, outcome === 'stopped' ? { outcome, actual: '已手动停止当前用例' } : result,
        outcome === 'stopped' ? undefined : image)
      activeCase = undefined
      if (requiresReview) break
      if (unsettled) {
        requiresReview = true
        message = '用例 #' + testCase.id + ' 已停止后续操作，请核对现场后重跑。' +
          (result.actual.includes('操作已暂停') ? result.actual : '无法确认弹窗已清理。')
        break
      }
      if (modelFailure && outcome !== 'stopped') throw modelFailure
      const next = cases[index + 1]
      if (strategy !== 'continue' && !['passed', 'stopped'].includes(outcome)) {
        if (strategy === 'stop' || outcome === 'uncertain') {
          requiresReview = true
          message = outcome === 'uncertain' ? `用例 #${testCase.id} 无法确认操作，已暂停，请核对现场。`
            : `用例 #${testCase.id} 未通过，已按计划停止任务。`
          break
        }
        if (next && preparationModelTimeout) {
          await event({ step: '跳过重启', actual: '前置准备的模型请求超时，保留应用环境继续下一条用例。' }, testCase.id)
        } else if (next && (!testCase.script || takeover) && !next.script) {
          try {
            await restartFor(testCase, next, image, signal)
          } catch (error) {
            if (!requiresReview) throw error
            break
          }
        }
      }
      const group = moduleFinished(testCase, outcome)
      if (!group) continue
      const record = data => event({ ...data, exploration: group.index })
      if (!group.passed) {
        await record({ step: '跳过探索', outcome: 'uncertain', actual: '该模块存在未通过或已停止的用例。' })
        continue
      }
      await checkControl()
      await record({ step: '开始探索', expected: group.spec.goal, actual: group.spec.module + ' · 计划 ' + group.spec.rounds + ' 轮' })
      explorationSignal = AbortSignal.any([signal, AbortSignal.timeout(180000)])
      try {
        const count = await executor.explore(testCase, group.spec, record, explorationSignal, checkControl)
        await record({ step: '探索结束', actual: '已完成 ' + count + ' 轮探索，发现仅供人工复核。' })
      } catch (error) {
        signal.throwIfAborted()
        const reason = explorationSignal.aborted ? '模块探索超过 180 秒。' : error.message
        await record({ step: '探索中止', outcome: 'error', actual: reason, screenshot: await screenshot() })
        if (error.unsettled) {
          message = '探索后无法确认界面已恢复，请核对客户端。已停止后续操作。'
          break
        }
      } finally {
        explorationSignal = undefined
      }
    }
  } catch (error) {
    const timedOutStep = error instanceof StepTimeoutError
    const cause = signal.reason ?? (timedOutStep ? error : modelFailure ?? error)
    message = String(cause?.message || '节点执行已中断').slice(0, 500)
    if (cause?.transportCode) {
      requiresReview = true
      console.error(message)
    }
    if (!signal.aborted) {
      const image = executor ? await screenshot() : undefined
      const step = timedOutStep ? `第 ${error.number} 步执行超时` : '执行中断'
      await event({ step, outcome: 'error', actual: message, screenshot: image }, activeCase?.id).catch(() => {})
    }
  } finally {
    // Preserve partial reports on preflight errors, cancellation and timeouts.
    if (activeCase || message) await saveReport(activeCase?.id ?? 0)
    await executor?.close().catch(error => console.error('释放执行环境失败：', error.message))
    try {
      if (!requiresReview) await app?.close?.()
    } catch (error) {
      message ||= error.message
      console.error(error.message)
      await event({ step: '关闭 Windows 软件', outcome: 'error', actual: error.message }).catch(() => {})
    }
    clearInterval(timer)
    if (!signal.aborted) await flushRecoveries().catch(error => console.warn('回传通信记录失败：', error.message))
    const result = await update('finish', { message: message.slice(0, 500), requires_review: requiresReview })
      .catch(error => console.error('回传结束状态失败：', error.message))
    if (result) console.log(`任务 #${task.id} ${result.status}`)
  }
}

export function buildClaim(config) {
  const android = config.engine === 'midscene-android'
  const claim = android ? { engine: config.engine, target: config.target }
    : { project: config.project, engine: config.engine, windows_launch: config.windowsLaunch }
  if (config.engine !== 'simulator') {
    if (scriptProject(config)) {
      claim.script_ai_fallback = true
      claim.script_project = scriptProject(config)
      claim.script_commit = scriptCommit(config)
    }
    claim.model_source = 'platform'
    claim.skill_catalog = true
    claim.platform_skill = true
    claim.module_exploration = true
    claim.exploration_rounds = true
    claim.midscene_yaml = true
    claim.midscene_test = nativeFormat
    claim.page_recovery = true
    claim.goal_preparation = true
    claim.skill_preparation = true
    claim.case_failure_strategy = true
    claim.midscene_restart_retry = true
    claim.sensor_preparation = config.engine === 'midscene-desktop'
    claim.skill_connection = config.engine === 'midscene-desktop'
    claim.skill_sensor_scope = claim.skill_connection
  }
  return claim
}

export function stopRunner() { exit.abort() }

export async function runWorker(config, { report = () => {}, sync } = {}) {
  let online = false
  let working = false
  let claiming = false
  let refreshing = false
  const android = config.engine === 'midscene-android'
  const sendHeartbeat = body => retryPlatform('节点心跳',
    () => request(config, 'heartbeat/', body, { signal: exit.signal }), { signal: exit.signal })
  const heartbeat = async () => {
    if (sync && !working) await sync(config)
    let target
    if (android) {
      const { checkAndroidTarget } = await import('./android.mjs')
      target = await sendHeartbeat()
      await checkAndroidTarget(target)
    }
    await sendHeartbeat({ hostname: hostname(), script_commit: scriptCommit(config), script_error: config.scriptError, agent_version: `automation-runner/${runnerVersion}/${config.engine}`, target,
      windows_launch: config.windowsLaunch, project: config.project })
    config.target = target
    online = true
    if (!working) report({ state: 'online', message: config.engine === 'heartbeat' ? '仅心跳，不领取测试任务' :
      config.scriptError ? '仅 AI · ' + config.scriptError : config.script ?
        '脚本已同步 ' + config.script.commit.slice(0, 8) + ' · 等待任务' : '等待平台下发任务' })
  }
  const refresh = async (initial = false) => {
    if (claiming || refreshing || exit.signal.aborted) return
    refreshing = true
    try { await heartbeat() }
    catch (error) {
      online = false
      if (initial && (sync || !android || [401, 403].includes(error.status))) throw error
      report({ state: 'error', message: error.message })
      config.target = undefined
      console.error('心跳失败：', error.message)
      if ([401, 403].includes(error.status) || (!android && error.status === 400)) exit.abort()
    } finally { refreshing = false }
  }
  await refresh(true)
  const timer = setInterval(refresh, 30000)
  console.log(`执行器 v${runnerVersion} 已启动 · ${config.engine} · Ctrl+C 停止`)
  if (config.windowsLaunch) console.log(`软件启动路径  ${config.windowsLaunch.path}`)
  try {
    while (!exit.signal.aborted) {
      if (!online || refreshing || config.engine === 'heartbeat' || (android && !config.target)) {
        await sleep(3000, undefined, { signal: exit.signal }).catch(() => {})
        continue
      }
      const claim = buildClaim(config)
      claiming = true
      const task = await request(config, 'worker/claim/', claim).catch(error => {
        if ([401, 403].includes(error.status)) throw error
        report({ state: 'error', message: '领单失败，' + error.message })
        console.error('领单失败：', error.message)
        return null
      })
      claiming = false
      if (task) {
        working = true
        report({ state: 'working', message: '任务 #' + task.id + ' · ' + task.version_name + ' · ' + task.cases.length + ' 条用例' })
        try { await runTask({ ...config, target: claim.target }, task) }
        finally {
          working = false
          if (sync) await refresh()
        }
      }
      await sleep(3000, undefined, { signal: exit.signal }).catch(error => {
        if (!exit.signal.aborted) throw error
      })
    }
  } finally {
    clearInterval(timer)
  }
}

async function main() {
  process.on('SIGINT', stopRunner)
  process.on('SIGTERM', stopRunner)
  await runWorker(await loadConfig())
}

if (import.meta.main ?? (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url)) main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})

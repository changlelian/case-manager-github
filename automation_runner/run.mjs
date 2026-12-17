import { readFile } from 'node:fs/promises'
import { hostname } from 'node:os'
import { pathToFileURL } from 'node:url'
import { setTimeout as sleep } from 'node:timers/promises'
import { createDesktop, createSimulator, StepTimeoutError } from './executors.mjs'
import { taskCases } from './skill-context.mjs'
import { nativeFormat, readNativeCase } from './midscene-test.mjs'
import { restartWithMidscene } from './midscene-restart.mjs'
import { joinAttempts } from './report.mjs'
import { explorationSchedule } from './exploration.mjs'
import { platformModelOptions } from './platform-model.mjs'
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
    headers: { Authorization: `Bearer ${token}`, ...(reportLease
      ? { 'Content-Type': 'application/gzip', 'X-Task-Lease': reportLease }
      : { 'Content-Type': 'application/json' }) },
    body: reportLease ? body : JSON.stringify(body),
  })
  if (response.status === 204) return null
  if (!response.ok) {
    if (path.endsWith('/vision/')) {
      const data = await response.json().catch(() => null)
      if ([400, 413].includes(response.status) && typeof data?.detail === 'string') {
        throw new Error(data.detail.slice(0, 200))
      }
      if ([404, 409].includes(response.status)) {
        throw Object.assign(new Error('用例已停止或模型调用权限已过期。'), { status: response.status })
      }
      throw new Error(`平台视觉模型请求失败（HTTP ${response.status}）`)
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

export async function runTask(config, task, services = {}) {
  const send = services.request ?? request
  const strategy = task.failure_strategy ?? 'continue'
  const android = config.engine === 'midscene-android'
  const androidTarget = config.target
  let executor
  let app
  let sequence = 0
  let controlBusy = false
  let activeCase
  let explorationSignal
  let preparationSignal
  const stop = new AbortController()
  const signal = AbortSignal.any([stop.signal, exit.signal])
  const update = (operation, data = {}) => send(config, `worker/tasks/${task.id}/`, { lease: task.lease, operation, ...data })
  const applyControl = result => {
    if (result.status === 'cancelling') stop.abort(new Error('已手动停止任务'))
    signal.throwIfAborted()
    if (activeCase && result.stop_case_id === activeCase.id) {
      activeCase.controller.abort(new Error('已手动停止当前用例'))
    }
  }
  const checkControl = async () => applyControl(await update('poll'))
  const timer = setInterval(async () => {
    if (controlBusy || signal.aborted) return
    controlBusy = true
    try { await checkControl() } catch (error) { stop.abort(error) } finally { controlBusy = false }
  }, 1500)
  const event = async (data, caseId = null) => {
    signal.throwIfAborted()
    const payload = { ...data, sequence: ++sequence, case_id: caseId, step: Array.from(data.step).slice(0, 120).join(''),
      actual: String(data.actual ?? '').slice(0, 12000), expected: String(data.expected ?? '').slice(0, 12000),
      outcome: data.outcome ?? 'passed', screenshot: data.screenshot?.length <= 500_000 ? data.screenshot.toString('base64') : '' }
    const result = await update('event', { event: payload }).catch(async error => {
      if (error.status && error.status < 500) throw error
      return update('event', { event: payload })
    })
    applyControl(result)
    return result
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
      await upload().catch(error => {
        if (error.status && error.status < 500) throw error
        return upload()
      })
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
      cases.push(config.engine === 'simulator' ? snapshot :
        await readNativeCase(snapshot, config.engine === 'midscene-android'))
    }
    const moduleFinished = explorationSchedule(cases, task.explorations)
    let modelOptions
    if (config.engine !== 'simulator') {
      modelOptions = platformModelOptions(task.vision_model, async (completion, modelSignal, timeoutMs) => {
        // The SDK may retry a transient transport error. Each attempt must
        // reach the proxy, and a recovered attempt must clear the old error.
        modelFailure = undefined
        preparationModelTimeout = false
        const executionSignal = preparationSignal ?? explorationSignal ?? activeCase?.signal ?? signal
        executionSignal.throwIfAborted()
        const requestSignal = modelSignal ? AbortSignal.any([executionSignal, modelSignal]) : executionSignal
        try {
          return await send(config, `worker/tasks/${task.id}/vision/`, { lease: task.lease, completion },
            { timeoutMs, signal: requestSignal })
        } catch (error) {
          if (error.status === 409) await checkControl()
          executionSignal.throwIfAborted()
          if (modelSignal?.reason instanceof StepTimeoutError) throw modelSignal.reason
          if (explorationSignal) throw error
          // An individual preparation timeout must not poison the client for
          // all remaining cases. Other transport/configuration errors remain fatal.
          if (preparationSignal && (error.name === 'TimeoutError' || error.code === 'AI_CALL_HARD_TIMEOUT' ||
              error.message.includes('单次请求超时'))) {
            preparationModelTimeout = true
            throw new Error('前置准备视觉模型请求超时，未开始正式测试。', { cause: error })
          }
          modelFailure = error.name === 'TimeoutError' || error.code === 'AI_CALL_HARD_TIMEOUT'
            ? new Error(`平台视觉模型单次请求超时（执行器等待 ${timeoutMs / 1000} 秒）。请检查模型服务。`)
            : error
          throw modelFailure
        }
      })
      await event({ step: '加载平台模型', actual: `${task.vision_model.name} · ${task.vision_model.family}` })
    }
    async function openSession(restarting = false, sessionSignal = signal) {
      await checkControl()
      sessionSignal.throwIfAborted()
      lastFrame = undefined
      if (android) {
        const createAndroid = services.createAndroid ?? (await import('./android.mjs')).createAndroid
        executor = await createAndroid(androidTarget, undefined, modelOptions)
        await executor.verify(task, sessionSignal)
        if (!restarting) await event({ step: '启动 Android App', actual: `${androidTarget.package} 已进入前台`, screenshot: await screenshot() })
        return
      }
      app = await (services.startWindowsApp ?? startWindowsApp)(config, task, sessionSignal)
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
    await openSession()
    for (const [index, testCase] of cases.entries()) {
      signal.throwIfAborted()
      preparationModelTimeout = false
      const controller = new AbortController()
      const caseSignal = AbortSignal.any([signal, controller.signal])
      activeCase = { id: testCase.id, controller, signal: caseSignal }
      applyControl(await update('start_case', { case_id: testCase.id }))
      let result
      const retry = strategy === 'retry' ? {
        allowed: () => !modelFailure && !preparationModelTimeout && !caseSignal.aborted,
        async restart(failure) {
          await checkControl()
          caseSignal.throwIfAborted()
          const image = await screenshot()
          const first = { ...failure, outcome: failure?.outcome ?? 'error' }
          await event({ ...first, step: '首次执行结果', screenshot: image }, testCase.id)
          caseSignal.throwIfAborted()
          try {
            activeCase.firstReport = await executor.takeReport?.(first, image)
          } catch (error) {
            console.warn('首次执行报告生成失败，保留执行日志。', error.message)
          }
          return restartFor(testCase, testCase, image, caseSignal)
        },
      } : undefined
      try {
        caseSignal.throwIfAborted()
        const checked = await executor.execute(testCase, async data => {
          caseSignal.throwIfAborted()
          await event({ ...data, screenshot: data.screenshot ?? await screenshot() }, testCase.id)
          caseSignal.throwIfAborted()
        }, caseSignal, value => { preparationSignal = value }, retry)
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
        } else if (next) {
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
    message = String(timedOutStep ? error.message : modelFailure?.message || error?.message || '节点执行已中断').slice(0, 500)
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
    claim.model_source = 'platform'
    claim.skill_catalog = true
    claim.platform_skill = true
    claim.module_exploration = true
    claim.exploration_rounds = true
    claim.midscene_yaml = true
    claim.midscene_test = nativeFormat
    claim.case_failure_strategy = true
    claim.midscene_restart_retry = true
    claim.sensor_preparation = config.engine === 'midscene-desktop'
  }
  return claim
}

async function main() {
  process.on('SIGINT', () => exit.abort())
  process.on('SIGTERM', () => exit.abort())
  const config = await loadConfig()
  const android = config.engine === 'midscene-android'
  const heartbeat = async () => {
    let target
    if (android) {
      const { checkAndroidTarget } = await import('./android.mjs')
      target = await request(config, 'heartbeat/')
      await checkAndroidTarget(target)
    }
    await request(config, 'heartbeat/', { hostname: hostname(), agent_version: `automation-runner/${runnerVersion}/${config.engine}`, target,
      windows_launch: config.windowsLaunch, project: config.project })
    config.target = target
  }
  const refresh = async (initial = false) => {
    try { await heartbeat() }
    catch (error) {
      if (initial && (!android || [401, 403].includes(error.status))) throw error
      config.target = undefined
      console.error('心跳失败：', error.message)
      if ([401, 403].includes(error.status) || (!android && error.status === 400)) exit.abort()
    }
  }
  await refresh(true)
  const timer = setInterval(refresh, 30000)
  console.log(`执行器 v${runnerVersion} 已启动 · ${config.engine} · Ctrl+C 停止`)
  if (config.windowsLaunch) console.log(`软件启动路径  ${config.windowsLaunch.path}`)
  try {
    while (!exit.signal.aborted) {
      if (android && !config.target) {
        await sleep(3000, undefined, { signal: exit.signal }).catch(() => {})
        continue
      }
      const claim = buildClaim(config)
      const task = await request(config, 'worker/claim/', claim).catch(error => {
        if ([401, 403].includes(error.status)) throw error
        console.error('领单失败：', error.message)
        return null
      })
      if (task) await runTask({ ...config, target: claim.target }, task)
      await sleep(3000, undefined, { signal: exit.signal }).catch(error => {
        if (!exit.signal.aborted) throw error
      })
    }
  } finally {
    clearInterval(timer)
  }
}

if (import.meta.main ?? (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url)) main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})

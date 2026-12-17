import { execFile, spawn } from 'node:child_process'
import { once } from 'node:events'
import { win32 } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { isDeepStrictEqual, promisify } from 'node:util'

const execFileAsync = promisify(execFile)

export function validateWindowsLaunch(config) {
  const launch = config.windowsLaunch
  if (launch == null) return
  if (config.engine !== 'midscene-desktop') throw new Error('自动启动软件需要 Midscene 桌面模式。')
  if (typeof launch.path !== 'string' || !/^[a-z]:\\[^<>:"|?*\x00-\x1f]+\.exe$/i.test(launch.path)
      || launch.path.slice(3).split('\\').some(part => !part || /[ .]$/.test(part))) {
    throw new Error('请检查测试主机上的 EXE 完整路径。')
  }
  if (!Array.isArray(launch.arguments) || launch.arguments.length > 32 ||
      launch.arguments.some(arg => typeof arg !== 'string' || arg.length > 512 || /[\r\n\0]/.test(arg))
      || !Number.isInteger(launch.wait_seconds) || launch.wait_seconds < 0 || launch.wait_seconds > 300
      || typeof launch.close_after !== 'boolean') {
    throw new Error('Windows 启动参数、等待时间或关闭方式无效，请重新下载配置。')
  }
}

export function appEnvironment(env = process.env) {
  // Electron's fork() sets ELECTRON_RUN_AS_NODE again after the parent filters its env.
  // Passing it to another Electron EXE runs Node instead of opening the client.
  return Object.fromEntries(Object.entries(env).filter(([key]) =>
    !/^(AUTOMATION_|MIDSCENE_|ELECTRON_|CASE_RUNNER_)/i.test(key)))
}

// Read only the client window's established sensor sockets. No device requests.
export async function sensorPeers(pid, signal) {
  if (!Number.isSafeInteger(pid) || pid <= 0) throw new Error('无法确认客户端进程。')
  const { stdout } = await execFileAsync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', `
    $ErrorActionPreference = 'Stop'
    $filter = "OwningProcess = $env:APP_PID AND State = 5 AND RemotePort = 5055"
    Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetTCPConnection -Filter $filter |
      Select-Object -ExpandProperty RemoteAddress -Unique
  `], { env: { ...appEnvironment(), APP_PID: String(pid) }, signal, timeout: 8000, windowsHide: true })
  return stdout.trim().split(/\s+/).filter(Boolean).map(ip => ip.replace(/^::ffff:/i, ''))
}

// The script is constant. Never interpolate the application's path or arguments into PowerShell.
async function queryProcess(path, pid, { capture = false, started = '' } = {}) {
  const { stdout } = await execFileAsync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', `
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $session = (Get-Process -Id $PID).SessionId
    if ($env:APP_CHILD_PID) {
      $app = Get-Process -Id ([int]$env:APP_CHILD_PID) -ErrorAction SilentlyContinue
      if (!$app) { return }
      if ($app.SessionId -ne $session -or $app.Path -ne $env:APP_EXE) { throw 'Application changed' }
      if ($env:APP_STARTED -and $app.StartTime.ToUniversalTime().Ticks.ToString() -ne $env:APP_STARTED) {
        throw 'Application instance changed'
      }
      if (!$app.CloseMainWindow() -or !$app.WaitForExit(5000)) { throw 'Window still open' }
    } else {
      $name = [IO.Path]::GetFileNameWithoutExtension($env:APP_EXE)
      $apps = @(Get-Process | Where-Object {
        $_.SessionId -eq $session -and $_.ProcessName -eq $name -and $_.Path -eq $env:APP_EXE
      })
      if ($apps.Count) {
        if ($env:APP_CAPTURE) {
          # Electron renderer, GPU and utility processes share the executable path.
          $owners = @($apps | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero })
          if (!$owners.Count) { return 'no-window' }
          if ($owners.Count -ne 1) { return 'multiple' }
          @{ pid = $owners[0].Id; started = $owners[0].StartTime.ToUniversalTime().Ticks.ToString() } | ConvertTo-Json -Compress
          return
        }
        $title = $apps.MainWindowTitle | Where-Object { $_ } | Select-Object -First 1
        if ($title) { $title } else { $name }
      }
    }
  `], {
    env: { ...appEnvironment(), APP_EXE: path, APP_CHILD_PID: pid ? String(pid) : '',
      APP_CAPTURE: capture ? '1' : '', APP_STARTED: started },
    windowsHide: true, timeout: 12000,
  })
  const value = stdout.trim()
  if (capture && value === 'no-window') throw new Error('软件进程已存在，但未找到主窗口。请打开主窗口后重试。')
  if (capture && value === 'multiple') throw new Error('启动路径对应多个主窗口，无法确定重启目标，请只保留一个测试实例。')
  return capture && value ? JSON.parse(value) : value
}

// The EXE name and the visible title often differ. Resolve the title after launch
// from that path, never from an unrelated process or an old config's display name.
export async function desktopTarget(config, lookup = queryProcess) {
  if (!config.windowsLaunch) return config.targetName.trim()
  const path = config.windowsLaunch.path
  const title = await lookup(path)
  if (!title) throw new Error(`启动路径对应的程序未运行，请检查 ${path}。`)
  return title
}

export async function startWindowsApp(config, task, signal, services = { checkProcess: queryProcess, spawn, sleep }) {
  const launch = config.windowsLaunch
  if (!isDeepStrictEqual(launch ?? null, task.windows_launch ?? null)) {
    throw new Error('任务与本机启动配置不一致，请核对并重新下载配置。')
  }
  if (!launch) return null
  validateWindowsLaunch(config)
  signal.throwIfAborted()
  const restart = ['restart', 'retry'].includes(task.failure_strategy)
  const running = await services.checkProcess(launch.path, undefined, { capture: restart })
  signal.throwIfAborted()
  if (running && restart) {
    // Reuse and restart only the exact process observed at task startup.
    if (!Number.isSafeInteger(running.pid) || running.pid <= 0 || !/^\d+$/.test(running.started)) {
      throw new Error('无法确认已运行的软件实例，未接管该窗口。')
    }
    return {
      reused: true,
      async closeForRestart() {
        signal.throwIfAborted()
        try {
          await services.checkProcess(launch.path, running.pid, { started: running.started })
        } catch {
          throw new Error('原窗口已变更或无法正常关闭，请检查是否有未保存的内容或弹窗。')
        }
      },
    }
  }
  if (running) return { reused: true }

  // Only launch the locally configured executable. The task cannot supply commands.
  const child = services.spawn(launch.path, launch.arguments, {
    cwd: win32.dirname(launch.path), shell: false, stdio: 'ignore', env: appEnvironment(), detached: true,
  })
  try {
    await once(child, 'spawn')
  } catch (error) {
    throw new Error(`无法启动 ${launch.path}（${error.code}），请检查文件路径和运行权限。`)
  }
  child.unref()
  const ended = new AbortController()
  const onExit = () => ended.abort()
  child.once('exit', onExit)
  if (child.exitCode != null || child.signalCode != null) onExit()
  const closeChild = async () => {
    if (child.exitCode !== null || child.signalCode !== null) return
    try {
      await services.checkProcess(launch.path, child.pid)
    } catch {
      throw new Error('未能正常关闭本次启动的软件，请检查是否有未保存的内容或弹窗。')
    }
  }
  const close = async () => { if (launch.close_after) await closeChild() }
  try {
    ended.signal.throwIfAborted()
    await services.sleep(launch.wait_seconds * 1000, undefined, { signal: AbortSignal.any([signal, ended.signal]) })
    return { reused: false, close, closeForRestart: closeChild }
  } catch (error) {
    await close()
    signal.throwIfAborted()
    if (ended.signal.aborted) {
      const exit = child.signalCode ? '信号 ' + child.signalCode : '退出码 ' + (child.exitCode ?? '未知')
      throw new Error('软件在启动等待期间退出（' + exit + '，等待设置 ' + launch.wait_seconds + ' 秒）。请检查启动参数和运行环境。')
    }
    throw error
  } finally {
    child.off('exit', onExit)
  }
}

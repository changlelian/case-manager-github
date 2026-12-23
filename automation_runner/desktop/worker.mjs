import { syncScripts } from './script-sync.mjs'
import { stat } from 'node:fs/promises'
import { platformApi, parseRunnerConfig, runWorker, stopRunner } from '../run.mjs'
import { retryPlatform } from '../platform-retry.mjs'
import { prepareAdb } from './adb.mjs'
import { chooseDevice, platformRequest, validateNode } from './connection.mjs'

export async function runDesktop({ info, token, root, install, serial }, report) {
  const settings = body => platformRequest(info.origin, token, 'desktop/', body)
  const config = { api: platformApi(info.origin), nodeToken: token, engine: {
    windows: 'midscene-desktop', android: 'midscene-android', linux: 'heartbeat',
  }[info.platform] }
  let detected
  const sync = async () => {
    const node = await retryPlatform('读取节点配置', () => settings())
    validateNode(info, node)
    if (info.platform === 'windows') {
      const launch = node.windows_launch
      const parsed = parseRunnerConfig({ project: node.project, windowsLaunch: launch, engine: config.engine }, info.origin)
      if (!(await stat(launch.path).catch(() => null))?.isFile()) {
        throw new Error('找不到被测软件，请在平台核对路径：' + launch.path)
      }
      Object.assign(config, parsed)
      report({ name: node.name, target: launch.path })
      config.script = null
      config.scriptError = ''
      try {
        config.script = await syncScripts({ info, token, root }, node, report)
      } catch (error) {
        config.scriptError = (/^[一-鿿]/.test(error.message) ? error.message :
          '脚本下载或解压失败，请检查连接、磁盘空间及目录权限 ' + (error.code || '')).slice(0, 220)
        report({ message: config.scriptError })
      }
    } else if (info.platform === 'android') {
      const target = node.android_target
      if (!detected || detected.serial !== target.serial) {
        report({ name: node.name, state: 'connecting', message: install ? '正在准备 Android 工具' : '正在检测 Android 设备' })
        const devices = await prepareAdb(root, install)
        const chosen = chooseDevice(devices, target.serial || serial)
        if (!target.serial) {
          // Only bind a device with the configured app installed.
          const { checkAndroidTarget } = await import('../android.mjs')
          await checkAndroidTarget({ ...target, serial: chosen })
          await settings({ serial: chosen })
        }
        detected = devices.find(d => d.serial === chosen)
      }
      report({ name: node.name, target: detected.label + ' · ' + detected.serial + ' · ' + target.package })
    } else report({ name: node.name, target: 'Linux 主机心跳' })
  }
  await runWorker(config, { report, sync })
}

export function friendlyError(error) {
  let message = error.message
  if (message.includes('spawn adb ENOENT')) message = '未找到 ADB，请检查系统平台工具安装。'
  else if (message.includes('unauthorized')) message = '请解锁手机，并允许 USB 调试。'
  else if (/Command failed: adb .*shell pm path /.test(message)) message = '无法找到目标应用，请确认手机已安装应用，且节点的应用包名正确。'
  else if (message.includes('Command failed: adb')) message = '无法访问设备，确认 USB 授权、序列号及应用包名。'
  else if (message === 'fetch failed') message = '平台连接中断，正在重试。'
  return { state: 'error', message: message.slice(0, 320), needsAdb: error.needsAdb, devices: error.devices,
    terminal: [401, 403, 409].includes(error.status) || Boolean(error.needsAdb || error.devices) }
}

if (process.send) {
  process.once('disconnect', stopRunner)
  process.once('message', async params => {
    const report = value => { if (process.connected) process.send(value) }
    process.on('message', msg => { if (msg === 'stop') stopRunner() })
    try { await runDesktop(params, report) }
    catch (error) { report(friendlyError(error)) }
    finally { if (process.connected) process.disconnect() }
  })
}

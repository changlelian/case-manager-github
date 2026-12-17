import { execFile } from 'node:child_process'
import { setTimeout as sleep } from 'node:timers/promises'
import { promisify } from 'node:util'
import { AndroidAgent, AndroidDevice } from '@midscene/android'
import sharp from 'sharp'
import { executeDesktopCase } from './executors.mjs'
import { caseReporter } from './report.mjs'
import { exploreModule } from './exploration.mjs'

const execFileAsync = promisify(execFile)

function validateTarget(target) {
  if (typeof target?.serial !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(target.serial)
    || typeof target.package !== 'string' || !/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/.test(target.package)
    || !Number.isSafeInteger(target.project) || target.project < 1) {
    throw new Error('Android 节点缺少有效的序列号、包名或项目。')
  }
}

export async function checkAndroidTarget(target, run = execFileAsync) {
  validateTarget(target)
  const adb = async (...args) => (await run('adb', ['-s', target.serial, ...args], {
    windowsHide: true, timeout: 8000,
  })).stdout.trim()
  if (await adb('get-state') !== 'device') throw new Error('Android 实例离线或未授权。')
  if (!(await adb('shell', 'pm', 'path', target.package)).startsWith('package:')) {
    throw new Error(`未安装应用 ${target.package}。`)
  }
}

// Only the runner may launch the application configured by the administrator.
export class AppDevice extends AndroidDevice {
  guardsActions = true
  async screenshotBase64() {
    if (this.guardApp) await this.guardApp()
    return super.screenshotBase64()
  }

  actionSpace() {
    return super.actionSpace()
      .filter(action => !['RunAdbShell', 'Launch', 'Terminate'].includes(action.name))
      .map(action => ({
        ...action,
        call: async (...args) => {
          if (['AndroidHomeButton', 'AndroidRecentAppsButton'].includes(action.name)) {
            throw new Error('测试中不允许切换应用。')
          }
          const accepted = this.beforeDispatch ? await this.beforeDispatch() : await this.guardAction?.(action.name, args[0])
          if (this.guardApp) await this.guardApp()
          args[1]?.signal?.throwIfAborted()
          const result = await action.call(...args)
          accepted?.()
          return result
        },
      }))
  }
}

async function connect(target, modelOptions) {
  const device = new AppDevice(target.serial, { exposeRunAdbShellAction: false })
  try {
    await device.connect()
    const agent = new AndroidAgent(device, modelOptions)
    return { device, agent }
  } catch (error) {
    await device.destroy().catch(() => {})
    throw error
  }
}

export async function createAndroid(target, open = connect, modelOptions = {}) {
  validateTarget(target)
  const { device, agent } = await open(target, modelOptions)
  const focused = async () => (await (await device.getAdb()).getFocusedPackageAndActivity()).appPackage === target.package
  const checkApp = async () => {
    if (!await focused()) throw new Error(`前台应用已改变，已停止操作 ${target.package}。`)
  }
  return {
    takeReport: caseReporter(agent),
    async closeForRestart(signal) {
      signal.throwIfAborted()
      await device.terminate(target.package)
    },
    async verify(task, signal) {
      if (task.android_target?.serial !== target.serial || task.android_target?.package !== target.package
          || task.android_target?.project !== target.project) throw new Error('任务与 Android 目标不匹配。')
      signal.throwIfAborted()
      await device.launch(target.package)
      for (let attempt = 0; attempt < 30; attempt++) {
        signal.throwIfAborted()
        if (await focused()) {
          device.guardApp = checkApp
          return
        }
        await sleep(500, undefined, { signal })
      }
      throw new Error(`启动超时，${target.package} 未进入前台。`)
    },
    async screenshot() {
      await checkApp()
      const data = await device.screenshotBase64()
      const pixels = Buffer.from(data.replace(/^data:image\/[^;]+;base64,/, ''), 'base64')
      for (const size of [1280, 800, 480]) {
        const jpeg = await sharp(pixels).resize(size, size, { fit: 'inside', withoutEnlargement: true })
          .jpeg({ quality: 78 }).toBuffer()
        if (jpeg.length <= 500_000) return jpeg
      }
      throw new Error('Android 截图超过大小限制。')
    },
    async explore(testCase, spec, record, signal, checkControl) {
      return exploreModule({ agent, device, checkControl, signal, check: checkApp,
        capture: () => this.screenshot() }, testCase, spec, record)
    },
    async nativeSession() {
      await checkApp()
      return { agent, device, targetName: target.package }
    },
    async execute(testCase, record, signal, onPreparation, retry, waitForControl) {
      await checkApp()
      return executeDesktopCase(agent, target.package, testCase, record, signal, {
        checkAndroidApp: checkApp, capture: () => this.screenshot(), device, onPreparation, retry, waitForControl,
      })
    },
    close: () => agent.destroy(),
  }
}

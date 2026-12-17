import { homedir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { readEnrollment, sessionStore, bind, platformRequest } from './connection.mjs'
import { runDesktop, friendlyError } from './worker.mjs'
import { stopRunner } from '../run.mjs'

const root = join(process.env.XDG_CONFIG_HOME || join(homedir(), '.config'), 'case-runner')
const info = await readEnrollment(process.env.CASE_RUNNER_FILE)
const store = sessionStore(root, info)
const controller = new AbortController()
function stop() { controller.abort(); stopRunner() }
process.once('SIGINT', stop)
process.once('SIGTERM', stop)
let previous
function report(event) {
  const line = event.message || event.target
  if (line && previous !== line) console.log(line)
  previous = line
}
while (!controller.signal.aborted) {
  try {
    const token = await bind(info, store, t => platformRequest(info.origin, t, 'connect/', {}))
    await runDesktop({ info, token, root, install: process.env.CASE_ACCEPT_ANDROID_SDK === '1' }, report)
    break
  } catch (e) {
    const error = friendlyError(e)
    report(error)
    if (error.needsAdb) console.error('请安装 adb，或阅读 https://developer.android.com/studio#downloads 并接受 SDK 条款后设置 CASE_ACCEPT_ANDROID_SDK=1。')
    if (error.devices) console.error('请在平台填写设备序列号：', error.devices.map(d => d.serial).join(', '))
    if (error.terminal) { process.exitCode = 1; break }
    await sleep(10000, undefined, { signal: controller.signal }).catch(() => {})
  }
}

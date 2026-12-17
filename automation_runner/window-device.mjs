import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import {
  defineActionTap, defineActionDoubleClick, defineActionRightClick, defineActionHover,
  defineActionScroll, defineActionInput, defineActionClearInput, defineActionKeyboardPress,
} from '@midscene/core/device'
import sharp from 'sharp'
import { appEnvironment } from './windows.mjs'

const command = String.raw`
  $ErrorActionPreference = 'Stop'
  $wpf = Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'WPF'
  $refs = @('System.Drawing','System.Web.Extensions',"$wpf\UIAutomationClient.dll","$wpf\UIAutomationTypes.dll","$wpf\WindowsBase.dll")
  Add-Type -Path @($env:APP_BRIDGE, (Join-Path (Split-Path $env:APP_BRIDGE) 'WindowControls.cs')) -ReferencedAssemblies $refs
  [WindowBridge]::Run()
`

// Keep one binding per application session. Nothing from the model is executed as script.
function windowBridge(config) {
  let child, pending, closed = false
  const close = (error = new Error('后台窗口连接已关闭。')) => {
    if (closed) return
    closed = true
    pending?.reject(error)
    child?.kill()
  }
  function connect() {
    child = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Mta', '-Command', command], {
      windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
      env: {
        ...appEnvironment(), APP_BRIDGE: fileURLToPath(new URL('./WindowBridge.cs', import.meta.url)),
        APP_EXE: config.windowsLaunch?.path || '', APP_TITLE: config.targetName?.trim() || '',
      },
    })
    const failed = () => close(new Error('后台窗口服务不可用，请检查 Windows PowerShell、.NET Framework 和执行器文件。'))
    child.on('error', failed).once('exit', failed)
    child.stdin.on('error', failed)
    createInterface({ input: child.stdout }).on('line', line => {
      try {
        const { value, error } = JSON.parse(line)
        if (error) pending.reject(new Error(error))
        else pending.resolve(value)
      } catch { failed() }
    })
  }
  let queue = Promise.resolve()
  return {
    close,
    request(data, signal) {
      const send = async () => {
        signal?.throwIfAborted()
        if (closed) throw new Error('后台窗口服务已停止。')
        if (!child) connect()
        const timer = setTimeout(() => close(new Error('目标窗口响应超时，已停止隐式操作。')), 12000)
        try {
          return await new Promise((resolve, reject) => {
            pending = { resolve, reject }
            child.stdin.write(JSON.stringify(data) + '\n')
          })
        } finally {
          clearTimeout(timer)
          pending = undefined
        }
      }
      const result = queue.then(send)
      queue = result.catch(() => {})
      return result
    },
  }
}

const keys = new Map(Object.entries({
  enter: 13, return: 13, tab: 9, escape: 27, esc: 27, backspace: 8, delete: 46, space: 32,
  home: 36, end: 35, arrowleft: 37, arrowup: 38, arrowright: 39, arrowdown: 40,
}))

function center(target) {
  return { x: target?.center?.[0], y: target?.center?.[1] }
}

// Deliberately expose only window-local primitives. Never construct the default
// ComputerDevice, even when an application rejects background input.
export class WindowDevice {
  interfaceType = 'computer'
  guardsActions = true
  constructor(config, bridge = windowBridge(config)) {
    this.bridge = bridge
  }
  describe() { return 'Windows 应用窗口（隐式点击）' }
  async url() { return '' }
  async destroy() { this.bridge.close() }
  async processId() { return this.bridge.request({ op: 'processId' }, this.signal) }
  // Unlike size(), force a live check of the bound process, root and active popup.
  async checkWindow() { await this.bridge.request({ op: 'size' }, this.signal) }
  async controls(signal, { evidence = false } = {}) {
    const result = await this.bridge.request({ op: evidence ? 'evidenceControls' : 'controls' }, signal)
    return Array.isArray(result) ? result : []
  }
  async controlValue({ generation, index }, text, signal) {
    return await this.bridge.request({ op: 'controlValue', generation, index, text }, signal) === true
  }
  async activateControl({ generation, index }, action, signal) {
    const command = action.kind === 'input' ? { op: 'controlInput', text: action.value } : { op: 'controlTap' }
    this.dimensions = undefined
    return this.bridge.request({ ...command, generation, index }, signal)
  }
  async size() {
    return this.dimensions ?? this.bridge.request({ op: 'size' })
  }
  async screenshotBase64() {
    this.dimensions = undefined
    const { image, width, height } = await this.bridge.request({ op: 'capture' })
    this.dimensions = { width, height }
    return 'data:image/jpeg;base64,' + image
  }
  async evidence() {
    const { image } = await this.bridge.request({ op: 'evidence' })
    const pixels = Buffer.from(image, 'base64')
    for (const size of [1280, 800, 480]) {
      const jpeg = await sharp(pixels).resize(size, size, { fit: 'inside', withoutEnlargement: true })
        .jpeg({ quality: 78 }).toBuffer()
      if (jpeg.length <= 500_000) return jpeg
    }
    throw new Error('目标窗口截图过大。')
  }
  async send(data) {
    this.signal?.throwIfAborted()
    if (!this.dimensions) throw new Error('缺少目标窗口截图，已停止隐式操作。')
    await this.bridge.request(data, this.signal)
    await sleep(100, undefined, { signal: this.signal })
  }
  async pointer(op, point, options = {}) {
    const x = Math.round(point.x), y = Math.round(point.y)
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || y < 0 ||
        x >= this.dimensions?.width || y >= this.dimensions?.height) {
      throw new Error('操作坐标超出目标窗口。')
    }
    await this.send({ op, x, y, ...options })
  }
  async typeText(text, { target, replace }) {
    if (typeof text !== 'string' || text.length > 4096) throw new Error('隐式输入最多支持 4096 个字符。')
    if (!target && replace) throw new Error('隐式覆盖输入需要指定输入框。')
    if (target) await this.pointer('tap', center(target), { replace })
    await this.send({ op: 'text', text, replace })
  }
  actionSpace() {
    const clearInput = target => this.typeText('', { target, replace: true })
    return [
      defineActionTap(point => this.pointer('tap', point)),
      defineActionDoubleClick(point => this.pointer('double', point)),
      defineActionRightClick(point => this.pointer('right', point)),
      defineActionHover(point => this.pointer('hover', point)),
      defineActionScroll(async ({ locate, direction = 'down', distance, scrollType = 'singleAction' }) => {
        const { width, height } = await this.size()
        const point = locate ? center(locate) : { x: width / 2, y: height / 2 }
        const axis = scrollType === 'singleAction' ? direction : scrollType.slice(8).toLowerCase()
        const horizontal = axis === 'left' || axis === 'right'
        const ticks = scrollType === 'singleAction' ? Math.min(50, Math.max(1, Math.round((distance || 300) / 100))) : 100
        await this.pointer('wheel', point, { horizontal, delta: ticks * (axis === 'up' || axis === 'right' ? 120 : -120) })
      }),
      defineActionInput({ clearInput, typeText: (value, opts) => this.typeText(value, opts) }),
      defineActionClearInput(clearInput),
      defineActionKeyboardPress(async (name, { target }) => {
        const key = keys.get(name.toLowerCase())
        if (!key) throw new Error('隐式模式不支持该按键或快捷键。')
        if (target) await this.pointer('tap', center(target))
        await this.send({ op: 'key', key })
      }),
    ].map(action => ({
      ...action,
      call: async (...args) => {
        const accepted = await this.guardAction?.(action.name, args[0], { replay: args[1]?.replay })
        // Only formal test steps install the observer. Preparation and exploration stay isolated.
        const finish = await this.observeAction?.(action.name, args[0])
        args[1]?.signal?.throwIfAborted()
        const result = await action.call(...args)
        accepted?.()
        await finish?.()
        return result
      },
    }))
  }
}

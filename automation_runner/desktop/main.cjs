const { app, BrowserWindow, Menu, Tray, ipcMain, nativeImage, safeStorage, dialog, shell } = require('electron')
const { fork } = require('node:child_process')
const { join, resolve } = require('node:path')
const { mkdirSync } = require('node:fs')
const { createHash } = require('node:crypto')
const { version } = require('../package.json')
const root = join(app.getPath('appData'), 'case-runner')
const exe = process.env.CASE_RUNNER_FILE
const win = process.platform === 'win32'
const launcher = resolve(__dirname, '..', '..', win ? 'node.exe' : 'node')
let window, tray, info, connection, worker, timer, vault, starting = false, quitting = false
let state = { version, state: 'connecting', message: '正在连接平台', log: [] }
let serial, install = false, generation = 0

function update(change) {
  const log = state.log
  if (change.message && change.message !== state.message) {
    log.unshift(new Date().toLocaleTimeString('zh-CN', { hour12: false }) + '   ' + change.message)
    log.splice(80)
  }
  state = { ...state, ...change, log }
  if (window && !window.isDestroyed()) window.webContents.send('status', state)
  tray?.setToolTip('测试执行器 · ' + state.message.slice(0, 50))
}

function retry() {
  clearTimeout(timer)
  timer = setTimeout(start, 12000)
}

async function start() {
  if (worker || starting || quitting) return
  clearTimeout(timer)
  const current = ++generation
  starting = true
  update({ state: 'connecting', message: '正在连接平台', needsAdb: false, devices: [] })
  try {
    const store = connection.sessionStore(root, info, vault)
    const token = await connection.bind(info, store, ticket =>
      connection.platformRequest(info.origin, ticket, 'connect/', {}))
    if (current !== generation || quitting) return
    const env = { ...process.env }
    for (const key of Object.keys(env)) if (/^(AUTOMATION_|MIDSCENE_|ELECTRON_|NODE_OPTIONS)/i.test(key)) delete env[key]
    const child = fork(join(__dirname, 'worker.mjs'), [], {
      execPath: launcher, cwd: app.getPath('userData'), env, execArgv: [],
      windowsHide: true, stdio: ['ignore', 'ignore', 'pipe', 'ipc'],
    })
    child.stderr.resume()
    worker = child
    let end = false
    child.on('message', event => {
      if (current !== generation) return
      if (event.terminal) end = true
      update(event)
    })
    child.on('error', () => update({ state: 'error', message: '执行环境启动失败，请重新下载。' }))
    child.on('close', () => {
      worker = null
      clearTimeout(timer)
      if (quitting) return app.quit()
      if (current !== generation) {
        if (state.state === 'connecting') start()
      } else if (!end) {
        if (state.state !== 'error') update({ state: 'error', message: '连接中断，正在重试' })
        retry()
      }
    })
    child.send({ info, token, root, install, serial })
  } catch (error) {
    update({ state: 'error', message: error.message })
    if (![401, 403].includes(error.status)) retry()
  } finally { starting = false }
}

function stop(reconnect = false) {
  clearTimeout(timer)
  generation++
  update({ state: reconnect ? 'connecting' : 'stopped', message: reconnect ? '正在重新连接' : '已停止接收任务',
    needsAdb: false, devices: [] })
  if (worker) {
    const child = worker
    if (child.connected) child.send('stop')
    timer = setTimeout(() => { if (worker === child) child.kill() }, 15000)
  } else if (reconnect) start()
}

function show() { window?.show(); window?.focus() }
function quit() {
  if (state.state === 'working' && dialog.showMessageBoxSync(window, {
    type: 'warning', buttons: ['继续运行', '退出执行器'], message: '退出会中断当前任务，确认退出？',
  }) !== 1) return
  quitting = true
  if (worker) stop()
  else app.quit()
}

async function initialize() {
  connection = await import('./connection.mjs')
  info = await connection.readEnrollment(exe)
  const instance = createHash('sha256').update(info.origin + '/' + info.id).digest('hex').slice(0, 20)
  const profile = join(root, 'profiles', instance)
  mkdirSync(profile, { recursive: true, mode: 0o700 })
  app.setPath('userData', profile)
  if (!app.requestSingleInstanceLock()) return app.quit()
  app.on('second-instance', show)
  await app.whenReady()
  if (safeStorage.isEncryptionAvailable() && (win || safeStorage.getSelectedStorageBackend() !== 'basic_text')) vault = safeStorage
  if (win && !vault) throw new Error('无法访问当前用户的 Windows 凭证保护服务。')
  const trayIcon = nativeImage.createFromPath(join(__dirname, 'icon.png'))
  window = new BrowserWindow({ width: 500, height: 540, minWidth: 440, minHeight: 460,
    title: '测试执行器', icon: trayIcon, autoHideMenuBar: true, backgroundColor: '#f5f7fb',
    webPreferences: { preload: join(__dirname, 'preload.cjs'), sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  window.removeMenu()
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', event => event.preventDefault())
  window.on('close', e => {
    if (quitting) return
    e.preventDefault()
    if (win && tray) window.hide()
    else window.minimize()
  })
  tray = new Tray(trayIcon.resize({ width: 20, height: 20 }))
  tray.on('click', show)
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '显示执行器', click: show }, { label: '退出执行器', click: quit },
  ]))
  const login = { name: 'CaseRunner-' + instance, path: exe }
  ipcMain.on('action', (_, action, value) => {
    if (action === 'quit') return quit()
    if (action === 'license') return shell.openExternal('https://developer.android.com/studio#downloads')
    if (action === 'login' && win) {
      app.setLoginItemSettings({ ...login, openAtLogin: Boolean(value) })
      update({ auto: app.getLoginItemSettings(login).openAtLogin })
      return
    }
    if (state.state === 'working' || starting) return
    if (action === 'pair' && state.devices?.some(d => d.serial === value)) serial = value
    if (action === 'install' && state.needsAdb) install = true
    if (['pair','install','restart','stop'].includes(action)) stop(action !== 'stop')
  })
  await window.loadFile(join(__dirname, 'index.html'))
  update({ origin: info.origin, platform: { windows: 'Windows', android: 'Android', linux: 'Linux' }[info.platform],
    name: '节点 #' + info.id, auto: win ? app.getLoginItemSettings(login).openAtLogin : null })
  await start()
}

initialize().catch(error => {
  dialog.showErrorBox('无法启动测试执行器', error.message)
  quitting = true
  app.quit()
})

import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import test from 'node:test'
import { appEnvironment, desktopTarget, startWindowsApp, validateWindowsLaunch } from './windows.mjs'
import { verifyDesktop } from './executors.mjs'

const launch = {
  path: 'D:\\测试 软件\\Client.exe', arguments: ['--name', 'A & B'], wait_seconds: 15, close_after: true,
}
const config = { engine: 'midscene-desktop', windowsLaunch: launch }
const task = { windows_launch: structuredClone(launch) }

test('Windows clients do not inherit the desktop worker’s Electron Node mode or enrollment path', () => {
  const env = {
    ELECTRON_RUN_AS_NODE: '1', Electron_Run_As_Node: '1', CASE_RUNNER_FILE: 'local.exe',
    AUTOMATION_NODE_TOKEN: 'private', MIDSCENE_MODEL_API_KEY: 'private', Path: 'C:\\Windows', TEMP: 'temp',
  }
  assert.deepEqual(appEnvironment(env), { Path: 'C:\\Windows', TEMP: 'temp' })
  assert.equal(env.ELECTRON_RUN_AS_NODE, '1')
})

test('desktop preflight uses the configured EXE even with obsolete names and versions', async () => {
  const legacy = { ...config, targetName: 'OldClient', installedVersion: '5.0.1.14', softwareVersion: 'v5.0.0' }
  for (const input of [config, legacy]) {
    const title = await desktopTarget(input, async path => {
      assert.equal(path, launch.path)
      return '测试应用'
    })
    assert.equal(title, '测试应用')
    const prompts = []
    await verifyDesktop({ aiBoolean: async prompt => { prompts.push(prompt); return true } }, title, input.readyCondition)
    assert.match(prompts[0], /测试应用.*界面加载完成/)
    assert.doesNotMatch(prompts[0], /版本|5\.0|OldClient/)
  }
})

test('desktop preflight still checks running application, manual window and readiness', async () => {
  await assert.rejects(desktopTarget(config, async () => ''), /程序未运行/)
  const title = await desktopTarget({ targetName: '手动启动程序' })
  assert.equal(title, '手动启动程序')
  const agent = { aiBoolean: async prompt => {
    assert.match(prompt, /手动启动程序.*列表加载完成/)
    return false
  } }
  await assert.rejects(verifyDesktop(agent, title, '列表加载完成'), /界面就绪条件未通过预检/)
})

function fixture() {
  const stop = new AbortController()
  const child = Object.assign(new EventEmitter(), { pid: 123, exitCode: null, signalCode: null, unref() {} })
  const calls = []
  const services = {
    async checkProcess(path, pid) { calls.push([path, pid]); return false },
    spawn(path, args, options) {
      calls.push([path, args, options.cwd, options.shell])
      assert.equal(options.env.AUTOMATION_NODE_TOKEN, undefined)
      assert.equal(options.env.MIDSCENE_MODEL_API_KEY, undefined)
      queueMicrotask(() => child.emit('spawn'))
      return child
    },
    async sleep(ms) { calls.push(ms) },
  }
  return { child, calls, services, stop, start: () => startWindowsApp(config, task, stop.signal, services) }
}

test('desktop starts the local EXE once with literal arguments, then closes only that child', async () => {
  const { calls, start } = fixture()
  const app = await start()
  assert.equal(app.reused, false)
  assert.deepEqual(calls, [[launch.path, undefined], [launch.path, launch.arguments, 'D:\\测试 软件', false], 15000])
  await app.close()
  assert.deepEqual(calls.at(-1), [launch.path, 123])
})

test('manual mode, keep-open mode and a pre-existing process do not close software', async () => {
  const { calls, services, stop, start } = fixture()
  assert.equal(await startWindowsApp({}, {}, stop.signal, services), null)
  const keep = { ...launch, close_after: false }
  const app = await startWindowsApp({ ...config, windowsLaunch: keep }, { windows_launch: keep }, stop.signal, services)
  await app.close()
  assert.equal(calls.length, 3)
  services.checkProcess = async () => true
  assert.deepEqual(await start(), { reused: true })
  assert.equal(calls.length, 3)
})

test('a restart closes the bound Windows instance even if normal completion keeps it open', async () => {
  const { calls, services, stop } = fixture()
  const keep = { ...launch, close_after: false }
  const start = () => startWindowsApp({ ...config, windowsLaunch: keep },
    { windows_launch: keep, failure_strategy: 'restart' }, stop.signal, services)
  const child = await start()
  await child.closeForRestart()
  assert.deepEqual(calls.at(-1), [launch.path, 123])
  const instance = { pid: 345, started: '638888888888888888' }
  services.checkProcess = async (path, pid, options) => {
    calls.push([path, pid, options])
    if (options.capture) return instance
  }
  const existing = await start()
  assert.equal(existing.reused, true)
  assert.equal(existing.close, undefined)
  await existing.closeForRestart()
  assert.deepEqual(calls.at(-1), [launch.path, 345, { started: instance.started }])
  services.checkProcess = async () => true
  await assert.rejects(start(), /无法确认/)
  services.checkProcess = async () => { throw new Error('Window still open') }
  await assert.rejects(existing.closeForRestart(), /无法正常关闭/)
})

test('a task cannot change the local path or arguments or opt a manual node into launch', async () => {
  const { calls, services, stop } = fixture()
  for (const local of [{}, config]) {
    await assert.rejects(startWindowsApp(local, { windows_launch: { ...launch, arguments: [] } },
      stop.signal, services), /不一致/)
  }
  assert.deepEqual(calls, [])
  for (const invalid of [{ path: 'client.exe' }, { path: 'C:\\..\\app.exe' }, { path: 'C:\\x.cmd' },
    { path: '\\\\share\\app.exe' }, { arguments: 'text' }, { wait_seconds: 301 }, { close_after: 'false' }]) {
    assert.throws(() => validateWindowsLaunch({ ...config, windowsLaunch: { ...launch, ...invalid } }))
  }
  assert.throws(() => validateWindowsLaunch({ ...config, engine: 'simulator' }))
})

test('cancel during startup still closes this run’s child, and early exit fails startup', async () => {
  const { calls, services, stop, start } = fixture()
  services.sleep = async (ms, value, { signal }) => {
    stop.abort(new Error('cancelled'))
    signal.throwIfAborted()
  }
  await assert.rejects(start(), /cancelled/)
  assert.deepEqual(calls.at(-1), [launch.path, 123])
  const other = fixture()
  other.services.sleep = async (ms, value, { signal }) => {
    other.child.exitCode = 1
    other.child.emit('exit', 1)
    signal.throwIfAborted()
  }
  await assert.rejects(other.start(), /等待期间退出.*退出码 1/)
  assert.equal(other.calls.length, 2)
})

test('early exit code zero is reported even when the process exits before the wait begins', async () => {
  const { services, child, start } = fixture()
  services.spawn = () => {
    queueMicrotask(() => {
      child.emit('spawn')
      child.exitCode = 0
      child.emit('exit', 0)
    })
    return child
  }
  await assert.rejects(start(), err => err.message.includes('退出码 0') && !err.message.includes('A & B'))
})

test('spawn error reports the missing executable without logging arguments', async () => {
  const { services, child, start } = fixture()
  services.spawn = () => {
    queueMicrotask(() => child.emit('error', Object.assign(new Error('missing'), { code: 'ENOENT' })))
    return child
  }
  await assert.rejects(start(), error => error.message.includes('ENOENT') && !error.message.includes('A & B'))
})

import assert from 'node:assert/strict'
import test from 'node:test'
import sharp from 'sharp'
import { AppDevice, checkAndroidTarget, createAndroid } from './android.mjs'

const target = { serial: 'emulator-5554', package: 'com.example.app', project: 1 }
const task = { android_target: target }
const testCase = {
  skills: [{ kind: 'overview', body: '系统说明' }, { kind: 'module', body: '模块约束' }],
  actions: ['点击保存'], test_data: '回归测试', expected: '已保存', preconditions: '已登录',
  assertions: ['已保存'], policy: { verification: 'step', check_preconditions: true },
}

async function fixture(runtime) {
  const state = { active: '', calls: [], events: [], loads: 0 }
  const agent = {
    setAIContext(key, value) {
      state.loads++
      assert.equal(key, 'default')
      assert.match(value, /Android/)
      assert.ok(value.indexOf('系统说明') < value.indexOf('模块约束'))
    },
    async aiBoolean() { return true },
    async aiQuery() { return { checks: [{ id: 1, status: 'pass' }] } },
    async aiAct(prompt) { state.calls.push(prompt) },
    createInsight: () => ({ aiQuery: async () => ({
      checks: [{ id: 1, status: 'pass', actual: '已保存', frames: [1] }],
    }) }),
    async destroy() { state.closed = true },
  }
  const device = {
    async getAdb() { return { getFocusedPackageAndActivity: async () => ({ appPackage: state.active }) } },
    async launch(name) { state.active = name; state.calls.push(name) },
    async terminate(name) { state.active = ''; state.calls.push('terminate ' + name) },
    async screenshotBase64() {
      const png = await sharp({ create: { width: 40, height: 70, channels: 3, background: 'white' } }).png().toBuffer()
      return 'data:image/png;base64,' + png.toString('base64')
    },
  }
  const executor = await createAndroid(target, async () => ({ agent, device }), {}, runtime)
  const signal = new AbortController().signal
  return { state, device, executor, signal, run: () => executor.execute(testCase, data => state.events.push(data), signal) }
}

test('transient Android focus loss requires two consecutive matches and never repeats a tap', async () => {
  const notes = []
  const { executor, device, state, signal, run } = await fixture({ note: step => notes.push(step) })
  await executor.verify(task, signal)
  const sequence = [null, target.package, 'com.example.other', target.package, target.package]
  device.getAdb = async () => ({ getFocusedPackageAndActivity: async () =>
    ({ appPackage: state.calls.length > 1 && sequence.length ? sequence.shift() : target.package }) })
  assert.equal((await run()).passed, true)
  assert.deepEqual(sequence, [])
  assert.deepEqual(notes, ['等待应用恢复', '应用恢复前台'])
  assert.equal(state.calls.length, 2)
  await executor.close()
})

test('Android cancellation interrupts an outstanding ADB read and offline errors remain distinct', async () => {
  const { executor, device, signal } = await fixture()
  await executor.verify(task, signal)
  const controller = new AbortController()
  device.getAdb = async () => new Promise(() => {})
  const pending = device.guardApp(controller.signal)
  controller.abort(new Error('手动停止'))
  await assert.rejects(pending, /手动停止/)
  device.getAdb = async () => { throw new Error('device offline') }
  await assert.rejects(executor.screenshot(), /ADB.*offline/)
  await executor.close()
})

test('Android focus timeout blocks input and evidence capture without a second wait', async () => {
  const { executor, state, signal, run } = await fixture()
  await executor.verify(task, signal)
  state.active = 'com.example.other'
  await assert.rejects(run(), /前台应用恢复超时/)
  await assert.rejects(executor.screenshot(), /前台应用恢复超时/)
  assert.deepEqual(state.calls, [target.package])
  state.active = target.package
  assert.equal((await run()).passed, true)
  await executor.close()
})

test('Only an explicitly named, available Android instance with the installed package can connect', async () => {
  const commands = []
  const exec = async (cmd, args) => {
    assert.equal(cmd, 'adb')
    assert.deepEqual(args.slice(0, 2), ['-s', target.serial])
    commands.push(args.slice(2))
    return { stdout: commands.length === 1 ? 'device\n' : 'package:/data/base.apk\n' }
  }
  await checkAndroidTarget(target, exec)
  assert.deepEqual(commands, [['get-state'], ['shell', 'pm', 'path', target.package]])
  await assert.rejects(checkAndroidTarget({ ...target, serial: '' }, exec), /序列号/)
  await assert.rejects(checkAndroidTarget({ ...target, package: 'https://example.com' }, exec), /包名/)
  await assert.rejects(checkAndroidTarget(target, async () => ({ stdout: 'offline' })), /离线/)
  await assert.rejects(checkAndroidTarget(target, async () => ({ stdout: 'device' })), /未安装/)
})

test('The Android model can use touch and text but has no shell or app launch action', () => {
  const actions = new AppDevice(target.serial).actionSpace().map(action => action.name)
  for (const name of ['Tap', 'Input', 'Swipe']) assert.ok(actions.includes(name))
  for (const name of ['Launch', 'Terminate', 'RunAdbShell']) assert.ok(!actions.includes(name))
})

test('Android runs approved steps, applies skill checks and sends JPEG evidence', async () => {
  const { state, executor, signal, run } = await fixture()
  await executor.verify(task, signal)
  assert.equal(state.calls[0], target.package)
  assert.equal((await run()).passed, true)
  assert.match(state.calls[1], /回归测试.*点击保存/s)
  assert.equal(state.events.at(-1).expected, '已保存')
  const jpeg = await executor.screenshot()
  assert.equal((await sharp(jpeg).metadata()).format, 'jpeg')
  assert.ok(jpeg.length <= 500000)
  await executor.close()
  assert.ok(state.closed)
})

test('restart only terminates the configured Android package and honors cancellation', async () => {
  const { state, executor, signal } = await fixture()
  await executor.verify(task, signal)
  await assert.rejects(executor.closeForRestart(AbortSignal.abort()), { name: 'AbortError' })
  await executor.closeForRestart(signal)
  assert.deepEqual(state.calls, [target.package, 'terminate ' + target.package])
  await executor.close()
})

test('Android reuses context only within the current task and repeats the precheck', async () => {
  for (let i = 0; i < 2; i++) {
    const { state, executor, signal, run } = await fixture()
    await executor.verify(task, signal)
    await run()
    await run()
    assert.equal(state.loads, 1)
    assert.equal(state.events.filter(e => e.step === '技能执行前检查').length, 2)
    await executor.close()
  }
})

test('Mismatched, cancelled and out-of-app cases never send UI actions', async () => {
  const { state, executor, signal, run } = await fixture()
  await assert.rejects(executor.verify({ android_target: { ...target, project: 2 } }, signal), /不匹配/)
  await assert.rejects(executor.verify(task, AbortSignal.abort()), { name: 'AbortError' })
  state.active = 'com.example.other'
  await assert.rejects(run(), /前台应用/)
  await assert.rejects(executor.screenshot(), /前台应用/)
  assert.deepEqual(state.calls, [])
})

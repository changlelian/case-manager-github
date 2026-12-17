import test from 'node:test'
import assert from 'node:assert/strict'
import { parseDumpScript } from '@midscene/core'
import { getReportTpl, getVersion } from '@midscene/core/utils'
import { replayInfo, reportDocument } from '../src/views/automation/midsceneReport.js'

test('SDK reads the native dump without treating case or model text as markup', async () => {
  const title = '</script><script>unsafe()</script> $&'
  const data = { sdkVersion: getVersion(), executions: [{ name: title, tasks: [{ taskId: 'abc' }] }] }
  const html = await reportDocument(getReportTpl(), getVersion(), data, title)
  assert.equal(html.includes('unsafe()' + '</script>'), false)
  assert.deepEqual(JSON.parse(parseDumpScript(html)), { ...data, groupName: title })
  assert.ok(html.includes("default-src 'none'"))
})

test('preparation and blocked cases are separate from failed assertions during replay', async () => {
  const data = { events: [
    { sequence: 1, time: 10, step: '前置条件初检', outcome: 'uncertain', actual: '列表未打开' },
    { sequence: 2, time: 20, step: '用例结果', outcome: 'blocked', actual: '已达到准备上限' },
  ] }
  const html = await reportDocument(getReportTpl(), getVersion(), data, '准备回放')
  const events = JSON.parse(parseDumpScript(html)).executions
  assert.match(events[0].name, /待准备/)
  assert.match(events[1].name, /阻塞/)
  assert.deepEqual(events.map(event => event.tasks[0].status), ['finished', 'cancelled'])
})

test('picker recovery and conversion appear in the log without turning into failed assertions', async () => {
  const data = { events: [
    { sequence: 1, time: 1, step: '前置条件 · 重新规划', outcome: 'uncertain' },
    { sequence: 2, time: 2, step: '前置条件 · 指令解析', outcome: 'passed', actual: 'picker → dropdown' },
    { sequence: 3, time: 3, step: '前置条件 · 控件复核', outcome: 'uncertain' },
    { sequence: 4, time: 4, step: '前置条件准备结束', outcome: 'uncertain' },
  ] }
  const html = await reportDocument(getReportTpl(), getVersion(), data, '控件复核')
  const events = JSON.parse(parseDumpScript(html)).executions
  assert.match(events[1].name, /已转换/)
  assert.match(events[2].name, /复核中/)
  assert.deepEqual(events.map(e => e.tasks[0].status), ['finished', 'finished', 'finished', 'failed'])
})

test('historical data uses the SDK log format and preserves the verdict without inventing evidence', async () => {
  const data = { events: [{
    sequence: 1, time: 12345, step: '断言', outcome: 'failed', expected: '新名称', actual: '旧名称',
  }] }
  const html = await reportDocument(getReportTpl(), getVersion(), data, '回放')
  const task = JSON.parse(parseDumpScript(html)).executions[0].tasks[0]
  assert.equal(task.type, 'Log')
  assert.equal(task.status, 'failed')
  assert.equal(task.errorMessage, '旧名称')
  assert.equal(task.timing.start, 12345)
  assert.deepEqual(task.recorder, [])
})

test('exploratory observations are marked for review without generating a failed assertion', async () => {
  const data = { exploration: 1, events: [
    { sequence: 2, time: 123, step: '观察界面', outcome: 'uncertain', actual: '需核实列表完整性' },
  ] }
  const html = await reportDocument(getReportTpl(), getVersion(), data, '自主探索')
  const entry = JSON.parse(parseDumpScript(html)).executions[0]
  assert.match(entry.name, /待确认/)
  assert.equal(entry.tasks[0].status, 'finished')
})

test('replay includes image dimensions for Midscene and detects single-frame histories', async t => {
  const original = globalThis.Image
  t.after(() => {
    if (original) globalThis.Image = original
    else delete globalThis.Image
  })
  globalThis.Image = class {
    naturalWidth = 1280
    naturalHeight = 720
    async decode() {}
  }
  const first = { sequence: 1, time: 12345, step: '开始', image: 'YWJj', outcome: 'passed' }
  const data = { events: [first, { ...first, sequence: 2, image: 'ZGVm' }] }
  assert.equal(replayInfo(data).playable, true)
  assert.equal(replayInfo({ events: [first, first] }).playable, false)
  assert.equal(replayInfo({ events: [] }).playable, false)
  const html = await reportDocument(getReportTpl(), getVersion(), data, '回放')
  const { executions } = JSON.parse(parseDumpScript(html))
  assert.deepEqual(executions[0].tasks[0].uiContext.shotSize, { width: 1280, height: 720 })
})

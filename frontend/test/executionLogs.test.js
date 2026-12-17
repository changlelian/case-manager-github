import test from 'node:test'
import assert from 'node:assert/strict'
import { groupExecutionLogs, interruptionReason, isLogIssue, logLocation, matchingLogCases, selectLogGroup, taskLogKey } from '../src/views/automation/executionLogs.js'

test('interruption details preserve the network code and provide a fallback for older nodes', () => {
  const message = '任务 #28 · 平台视觉模型请求连接失败（UND_ERR_SOCKET），已重试 1 次。'
  assert.equal(interruptionReason({ status: 'interrupted', message }), message)
  assert.equal(interruptionReason({ status: 'interrupted', events: [{ step: '执行中断', actual: message }] }), message)
  assert.match(interruptionReason({ status: 'interrupted', message: 'fetch failed' }), /旧版/)
  assert.match(interruptionReason({ status: 'interrupted' }), /未回传/)
  assert.equal(interruptionReason({ status: 'completed', message }), '')
})

const cases = [9977, 9976, 9975].map(id => ({ id, module: '新建 JOB', title: '同名用例' }))
const events = [
  { id: 1, case_id: null, step: '启动软件' },
  { id: 2, case_id: 9977, has_screenshot: true },
  { id: 3, case_id: 9976, rule_issues: [{ reason: '无法确认' }] },
  { id: 4, case_id: 9977, is_result: true, outcome: 'failed' },
]

test('log groups separate task events, duplicate titles, evidence and unstarted cases', () => {
  const groups = groupExecutionLogs({ cases, events, status: 'completed' })
  assert.equal(selectLogGroup(groups, null).id, 9977)
  assert.deepEqual(groups.rows.map(item => item.status), ['failed', 'incomplete', 'unstarted'])
  assert.deepEqual(selectLogGroup(groups, taskLogKey).events, [events[0]])
  assert.deepEqual(selectLogGroup(groups, 9977).events, [events[1], events[3]])
  assert.deepEqual(selectLogGroup(groups, 9976).events, [events[2]])
  assert.deepEqual(selectLogGroup(groups, 9975).events, [])
  assert.deepEqual(matchingLogCases(groups.rows, '#9976'), [groups.rows[1]])
  assert.equal(matchingLogCases(groups.rows, 'job').length, 3)
  assert.equal(matchingLogCases(groups.rows, '同名').length, 3)
})

test('a pinned log keeps its ID and receives new steps while the live case changes', () => {
  const groups = groupExecutionLogs({ cases, events, status: 'running', current_case_id: 9976 })
  const selected = selectLogGroup(groups, null)
  assert.equal(selected.id, 9976)
  const next = groupExecutionLogs({ cases, status: 'running', current_case_id: 9975,
    events: [...events, { id: 5, case_id: 9976, is_result: true, outcome: 'passed' }] })
  assert.equal(selectLogGroup(next, null).id, 9975)
  assert.equal(selectLogGroup(next, selected.id).status, 'passed')
  assert.equal(selectLogGroup(next, selected.id).events.length, 2)
  assert.equal(selectLogGroup(next, taskLogKey).id, taskLogKey)
})

test('setup failures open directly on task evidence and history is not discarded', () => {
  const groups = groupExecutionLogs({ cases, events: [events[0]], status: 'interrupted' })
  assert.equal(selectLogGroup(groups, null).id, taskLogKey)
  assert.equal(selectLogGroup(groupExecutionLogs({ cases: [], events }), 9976).events.length, 1)
})

test('log header keeps the target identity without plan, timeout, device or fallback labels', () => {
  const report = {
    project_name: '跟踪系统', version_name: 'v5', node_name: '测试主机', windows_app: 'D:\\demo.exe',
    device_name: '样机', plan_name: '工件库回归', plan_revision: 52, vision_model: { timeout_seconds: 180 },
  }
  assert.equal(logLocation(report), '跟踪系统 · v5 · 测试主机 · D:\\demo.exe')
  assert.equal(logLocation({ ...report, android_package: 'com.example.app' }), '跟踪系统 · v5 · 测试主机 · com.example.app')
  assert.equal(logLocation({ node_name: '旧节点' }), '旧节点')
})

test('issue filter includes inconclusive results but leaves waiting and stopped cases out', () => {
  const issues = ['blocked', 'error', 'failed', 'uncertain', 'incomplete']
  const rows = [...issues, 'passed', 'running', 'pending', 'stopped', 'cancelling', 'unstarted']
    .map((status, i) => ({ id: i, title: '示例', status, module: i ? '新建 JOB' : null }))
  assert.deepEqual(rows.filter(isLogIssue).map(row => row.status), issues)
  assert.deepEqual(matchingLogCases(rows.filter(isLogIssue), '未分模块'), [rows[0]])
})

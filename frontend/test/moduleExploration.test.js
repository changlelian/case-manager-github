import test from 'node:test'
import assert from 'node:assert/strict'
import { defaultGoal, explorationRows, explorationSpecs, explorationError } from '../src/views/automation/moduleExploration.js'
import { groupExecutionLogs, selectLogGroup } from '../src/views/automation/executionLogs.js'

test('module selection retains the correct goal and omits deselected controls', () => {
  const rows = explorationRows(['工件库', '任务'], [])
  assert.deepEqual(explorationSpecs(rows), [])
  Object.assign(rows[0], { enabled: true, goal: ' 检查列表 ', controls: '工件库，历史、详情' })
  const selected = explorationSpecs(explorationRows(['工件库'], rows))
  assert.deepEqual(selected, [{ module: '工件库', goal: '检查列表', targets: ['工件库', '历史', '详情'], rounds: 3 }])
  assert.equal(explorationError(selected), '')
  assert.match(explorationError([{ ...selected[0], targets: ['详情', '详情'] }]), /重复/)
  assert.deepEqual(explorationRows([], rows), [])
})

test('only checked modules submit rounds, with a default goal and optional controls', () => {
  const rows = explorationRows(['工件库', '任务'], [])
  rows[1].enabled = true
  assert.deepEqual(explorationSpecs(rows), [{ module: '任务', goal: defaultGoal, targets: [], rounds: 3 }])
  for (const bad of [undefined, 0, 2.5, 6]) {
    rows[1].rounds = bad
    assert.match(explorationError(explorationSpecs(rows)), /探索轮次/)
  }
  rows[1].enabled = false
  assert.deepEqual(explorationSpecs(rows), [])
  assert.equal(explorationError(explorationSpecs(rows)), '')
  rows[1].enabled = true
  rows[1].rounds = 5
  const next = explorationRows(['任务', '报表'], rows)
  assert.equal(explorationSpecs(next)[0].rounds, 5)
  assert.equal(next[1].enabled, false)
  assert.deepEqual(explorationSpecs(explorationRows(['工件库'], next)), [])
})

test('exploration screenshots stay out of case counts, verdicts, and setup events', () => {
  const specs = explorationRows(['工件库', '任务'], [])
  const report = { status: 'running', cases: [{ id: 1, module: '工件库' }], explorations: specs, events: [
    { step: '启动' }, { case_id: 1, is_result: true, outcome: 'passed' },
    { exploration: 1, step: '开始探索' }, { exploration: 1, step: '观察界面', outcome: 'uncertain' },
  ] }
  const groups = groupExecutionLogs(report)
  assert.equal(groups.rows.length, 1)
  assert.equal(groups.rows[0].status, 'passed')
  assert.equal(groups.task.events.length, 1)
  assert.equal(selectLogGroup(groups, null).id, 'explore-1')
  assert.equal(selectLogGroup(groups, 'explore-2').events.length, 0)
  assert.equal(selectLogGroup(groups, 1).events.length, 1)
  report.events.push({ exploration: 1, step: '探索结束' })
  assert.equal(selectLogGroup(groupExecutionLogs(report), null).id, 1)
})

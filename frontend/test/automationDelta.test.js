import assert from 'node:assert/strict'
import test from 'node:test'
import { reactive } from 'vue'
import { groupExecutionLogs, appendExecutionEvents } from '../src/views/automation/executionLogs.js'

test('incremental events preserve row identity, sequence and results through finish', () => {
  const report = reactive({ cases: [{ id: 1 }, { id: 2 }], current_case_id: 1, status: 'running',
    events: [{ sequence: 2, case_id: 1 }] })
  const groups = reactive(groupExecutionLogs(report))
  const first = groups.active
  report.current_case_id = 2
  appendExecutionEvents(groups, report, [{ sequence: 1, case_id: 1 },
    { sequence: 3, case_id: 1, is_result: true, outcome: 'passed' }])
  assert.equal(groups.rows[0], first)
  assert.deepEqual(first.events.map(e => e.sequence), [1, 2, 3])
  assert.equal(first.status, 'passed')
  assert.equal(groups.active.id, 2)
  report.status = 'interrupted'
  appendExecutionEvents(groups, report, [])
  assert.equal(groups.rows[1].status, 'unstarted')
})

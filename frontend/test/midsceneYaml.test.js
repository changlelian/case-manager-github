import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { groupExecutionLogs } from '../src/views/automation/executionLogs.js'

const view = file => readFileSync(new URL('../src/views/automation/' + file + '.vue', import.meta.url), 'utf8')

test('plan and task previews show saved scripts; stale edits cannot be downloaded as current', () => {
  assert.match(view('AutomationPlanReview'), /<MidsceneYaml[^>]*:disabled="dirty/)
  assert.match(view('AutomationTaskForm'), /<MidsceneYaml[^>]*:item="row"/)
  assert.match(view('AutomationTaskForm'), /midscene_yaml: true/)
})

test('sensor preparation is visible before launch, including its target', () => {
  assert.match(view('AutomationTaskForm'), /row\.preparation\.sensor\.ip/)
  assert.match(view('SkillRuleSummary'), /rules\.preparation\.sensor\.ip/)
  assert.match(view('SkillPlatformRules'), /先准备.*再断言/)
  assert.doesNotMatch(view('SkillPlatformRules'), /准备阶段不会删除、覆盖记录或操作硬件/)
})

test('log YAML is loaded on demand by task and case, not inferred from a matching title', () => {
  const cases = [1, 2].map(id => ({ id, title: '回归', has_yaml: id === 2 }))
  const groups = groupExecutionLogs({ cases, events: [], status: 'completed' })
  assert.deepEqual(groups.rows.map(row => row.has_yaml), [false, true])
  assert.match(view('AutomationLogDrawer'), /<MidsceneYaml[^>]*:task-id="report.id"/)
  assert.match(view('MidsceneYaml'), /getCaseYaml\(props.taskId, props.item.id\)/)
  assert.doesNotMatch(view('MidsceneYaml'), /v-html/)
})

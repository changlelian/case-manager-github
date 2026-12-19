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
  assert.match(view('AutomationTaskForm'), /row\.preparation\.sensor_check_reason/)
  assert.match(view('SkillRuleSummary'), /rules\.preparation\.sensor_check_reason/)
  assert.match(view('SkillPlatformRules'), /先准备.*再断言/)
  assert.doesNotMatch(view('SkillPlatformRules'), /准备阶段不会删除、覆盖记录或操作硬件/)
})

test('page recovery and unsupported nodes are visible before launch and in the log', () => {
  assert.match(view('AutomationTaskForm'), /preview\.page_recovery\.unsupported/)
  assert.match(view('AutomationTaskForm'), /preview\.page_recovery\.max_actions/)
  assert.match(view('SkillPlatformRules'), /没有填写前置条件/)
  assert.match(view('AutomationLogDrawer'), /页面恢复未完成/)
})

test('log YAML is loaded on demand by task and case, not inferred from a matching title', () => {
  const cases = [1, 2].map(id => ({ id, title: '回归', has_yaml: id === 2 }))
  const groups = groupExecutionLogs({ cases, events: [], status: 'completed' })
  assert.deepEqual(groups.rows.map(row => row.has_yaml), [false, true])
  assert.match(view('AutomationLogDrawer'), /<MidsceneYaml[^>]*:task-id="report.id"/)
  assert.match(view('MidsceneYaml'), /getCaseYaml\(props.taskId, props.item.id\)/)
  assert.doesNotMatch(view('MidsceneYaml'), /v-html/)
})

test('preparation settings describe goal actions and support generic Windows and Android preparation', () => {
  assert.match(view('SkillPlatformRules'), /同名.*记录详情/)
  assert.match(view('SkillPlatformRules'), /policy.list_mode/)
  assert.doesNotMatch(view('SkillPlatformRules'), /allow_test_data|不会自动创建|不会代为登录|唯一匹配的已有记录/)
  assert.match(view('AutomationTaskForm'), /前置准备可按用例登录/)
  assert.match(view('ApplicationSkillList'), /前置条件准备方式/)
  assert.match(view('ApplicationSkillList'), /仅检查前置条件/)
  assert.match(view('ApplicationSkillList'), /支持 Windows 和 Android/)
  assert.match(view('AutomationTaskForm'), /row\.preparation\?\.skill_scope/)
  assert.doesNotMatch(view('ApplicationSkillList'), /传感器首次连接（Windows）/)
})

<template>
  <el-drawer v-model="reportOpen" title="执行日志" class="automation-log-drawer" size="min(1160px, 100vw)"
    destroy-on-close @opened="caseTree?.reveal()">
    <template #header="{ titleId }">
      <div class="log-header">
        <div class="task-toolbar">
          <h2 :id="titleId">执行日志</h2>
          <template v-if="report">
            <span class="task-name" :title="report.name">{{ report.name }}</span>
            <AutomationStatus :status="report.status" :started="!!report.started_at" />
            <div class="task-actions">
              <template v-if="currentCase">
                <el-button v-if="selectedId != null" link type="primary" :title="currentCase.title" @click="followCurrent">
                  跟随执行 #{{ currentCase.id }}
                </el-button>
                <el-button v-if="report.status === 'running' && !report.stop_case_requested" link type="danger"
                  :disabled="changing" :icon="SwitchButton" :title="currentCase.title" @click="stopCase(report, currentCase)">
                  {{ currentCase.id === selected.id ? '停止当前用例' : '停止用例 #' + currentCase.id }}
                </el-button>
                <span v-else>等待节点停止</span>
              </template>
              <el-button v-if="['queued', 'running'].includes(report.status)" size="small" plain
                :icon="report.status === 'queued' ? CircleClose : SwitchButton" :disabled="changing" @click="cancelTask(report)">
                {{ report.status === 'queued' ? '取消任务' : '停止任务' }}
              </el-button>
              <template v-if="canDelete(report)">
                <el-button v-if="canRetry" link :icon="Refresh" :disabled="changing" @click="retryTask">重跑失败及未执行用例</el-button>
                <el-button :icon="Delete" type="danger" link :disabled="changing" @click="deleteResults([report])">删除结果</el-button>
              </template>
            </div>
          </template>
        </div>
        <div v-if="report" class="report-meta">
          <span>{{ reportLocation }}</span>
          <el-tag v-if="report.vision_model?.name" size="small" type="info" effect="plain">{{ report.vision_model.name }}</el-tag>
        </div>
        <p v-if="interrupted" class="task-message interruption" role="status">
          <strong>中断原因</strong> {{ interrupted }}
        </p>
      </div>
    </template>

    <el-alert v-if="reportError" :title="reportError" type="error" show-icon :closable="false" />
    <div v-loading="reportLoading" class="report-body">
      <div v-if="report" class="log-workspace">
        <nav class="log-nav" aria-label="选择执行日志">
          <button type="button" class="task-entry" :aria-pressed="showingTask" @click="chooseGroup(taskLogKey)">
            <el-icon><Tickets /></el-icon>任务日志
            <span :class="{ error: taskHasErrors }">{{ groups.task.events.length }} 条</span>
          </button>
          <div v-if="groups.explorations.length" class="explore-filter">
            <el-select :model-value="showingExploration ? selected.id : null" size="small" filterable
              :placeholder="groups.exploring ? '探索中 · ' + groups.exploring.module : '自主探索（' + groups.explorations.length + ' 个模块）'"
              aria-label="选择探索模块" @change="chooseGroup">
              <el-option v-for="item in groups.explorations" :key="item.id" :value="item.id"
                :label="item.module + ' · ' + item.events.length + ' 条'" />
            </el-select>
          </div>
          <AutomationCaseTree ref="caseTree" v-model:search="query" v-model:only-issues="onlyIssues"
            :rows="matches" :current="position >= 0 ? selected : null" filter-label="仅看异常" :issue-count="issues.length"
            @select="chooseGroup($event.id)">
            <template #status="{ row }">
              <span class="case-state" :class="row.status">
                <el-icon v-if="row.status === 'running'" class="is-loading" aria-hidden="true"><Loading /></el-icon>
                {{ caseStatusLabels[row.status] }}
              </span>
            </template>
            <template #action="{ row }">
              <button type="button" class="preview-case" title="预览用例详情" :aria-label="'预览用例 #' + row.id + ' 详情'"
                @click.stop="previewCase = row" @keydown.enter.stop @keydown.space.stop>
                <el-icon aria-hidden="true"><View /></el-icon>
              </button>
            </template>
          </AutomationCaseTree>
        </nav>
        <section :key="selected.id" class="log-detail" aria-label="所选日志">
          <div class="log-heading">
            <h3 v-if="showingTask || showingExploration">{{ selected.title }}</h3>
            <h3 v-else><span>#{{ selected.id }}</span> {{ selected.title }}</h3>
            <div v-if="position >= 0 && navigationRows.length > 1" class="switcher">
              <el-button link :icon="ArrowLeft" aria-label="上一条用例" title="上一条用例"
                :disabled="position <= 0" @click="chooseGroup(navigationRows[position - 1].id)" />
              <span>{{ position + 1 }} / {{ navigationRows.length }}</span>
              <el-button link :icon="ArrowRight" aria-label="下一条用例" title="下一条用例"
                :disabled="position >= navigationRows.length - 1" @click="chooseGroup(navigationRows[position + 1].id)" />
            </div>
          </div>
          <div v-if="showingExploration" class="case-meta">
            <span>探索目标　{{ selected.goal }}</span>
            <span>计划 {{ selected.rounds }} 轮 · {{ selected.targets.length ? '可展开　' + selected.targets.join('、') : '仅观察画面' }}</span>
            <span>探索发现待人工复核，不计入用例结果</span>
          </div>
          <div v-else-if="showingTask">
            <p v-if="report.message && !interrupted" class="task-message">{{ report.message }}</p>
          </div>
          <div v-else class="case-meta">
            <span class="case-state" :class="selected.status">{{ caseStatusLabels[selected.status] }}</span>
            <span v-if="selected.module">{{ selected.module }}</span>
            <span v-if="verificationLabels[selected.verification]">{{ verificationLabels[selected.verification] }}</span>
            <el-popover v-if="selected.skills?.length" placement="bottom-start" trigger="click" :width="300">
              <template #reference>
                <el-button link>技能修订<el-icon class="el-icon--right"><ArrowDown /></el-icon></el-button>
              </template>
              <div v-for="skill in selected.skills" :key="skill.id">{{ skill.name }} · R{{ skill.number }}</div>
            </el-popover>
            <MidsceneYaml v-if="selected.has_yaml" :key="report.id + '-' + selected.id" :item="selected" :task-id="report.id" />
          </div>
          <SkillRuleIssues :events="visibleEvents" :cases="caseRows" @evidence="openEvidence" />
          <details v-for="item in assertionIssues" :key="item.id" class="assertion" :open="assertionIssues.length === 1">
            <summary>{{ item.actual?.startsWith('页面恢复未完成') ? '页面恢复' : item.outcome === 'blocked' ? '前置条件' : '预期与实际对比' }}</summary>
            <div class="comparison">
              <div><b>预期结果</b><p>{{ item.expected || '—' }}</p></div>
              <div><b>实际结果</b><p>{{ item.actual }}</p></div>
            </div>
          </details>
          <el-table :data="visibleEvents" row-key="id" class="step-table" size="small" :empty-text="emptyText">
            <el-table-column prop="step" label="步骤" min-width="135" />
            <el-table-column v-if="!showingExploration" prop="expected" label="预期" min-width="130" show-overflow-tooltip />
            <el-table-column prop="actual" :label="showingExploration ? '观察与发现' : '实际'" min-width="150" :show-overflow-tooltip="!showingExploration" />
            <el-table-column label="结果" width="96">
              <template #default="{ row }">
                <span v-if="showingExploration" :class="row.outcome">{{ row.step === '跳过探索' ? '已跳过' : explorationLabels[row.outcome] }}</span>
                <span v-else-if="row.outcome === 'stopped'">已停止</span>
                <span v-else-if="row.step === '通信恢复'" class="passed">已恢复</span>
                <span v-else-if="preparationEventLabel(row)" :class="row.outcome">{{ preparationEventLabel(row) }}</span>
                <span v-else-if="row.outcome === 'passed' && row.actual?.startsWith('复用元素 · ')" class="passed">已复用</span>
                <span v-else :class="row.outcome">{{ row.outcome === 'passed' && !row.expected && /^步骤 \d+/.test(row.step)
                  ? (row.actual?.includes('复用当前连接') ? '已复用' : '已操作') : outcomeLabels[row.outcome] }}</span>
              </template>
            </el-table-column>
            <el-table-column label="证据" width="70">
              <template #default="{ row }"><el-button v-if="row.has_screenshot" link type="primary" @click="openEvidence(row)">截图</el-button></template>
            </el-table-column>
          </el-table>
        </section>
      </div>
    </div>
  </el-drawer>

  <ExecutionCasePreview v-if="previewCase && reportId" :task-id="reportId" :row="previewCase" @closed="previewCase = null" />
  <el-dialog v-model="evidenceOpen" title="执行截图" width="min(940px, 98vw)" @closed="closeEvidence">
    <img v-if="evidenceUrl" class="evidence-image" :src="evidenceUrl" alt="测试步骤截图" />
  </el-dialog>
</template>

<script setup>
import { useVisiblePoll } from './useVisiblePoll'
import { computed, nextTick, ref, watch } from 'vue'
import { ArrowDown, ArrowLeft, ArrowRight, CircleClose, Delete, Loading, Refresh, SwitchButton, Tickets, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getAutomationEvidence, getAutomationTask, retryAutomationTask, stopAutomationCase } from '@/api/automationTasks'
import AutomationStatus from './AutomationStatus.vue'
import AutomationCaseTree from './AutomationCaseTree.vue'
import ExecutionCasePreview from './ExecutionCasePreview.vue'
import {
  appendExecutionEvents, caseStatusLabels, groupExecutionLogs, interruptionReason, isLogIssue, logLocation, matchingLogCases,
  preparationEventLabel, selectLogGroup, taskLogKey,
} from './executionLogs'
import SkillRuleIssues from './SkillRuleIssues.vue'
import MidsceneYaml from './MidsceneYaml.vue'
import { verificationLabels } from './skillRules'
import { canDelete, errorText, useTaskActions } from './useTaskActions'

const reportId = defineModel({ type: Number, default: null })
const emit = defineEmits(['changed'])
const reportOpen = computed({
  get: () => reportId.value != null,
  set: visible => { if (!visible) reportId.value = null },
})
const outcomeLabels = { passed: '通过', failed: '断言失败', uncertain: '无法确认', blocked: '阻塞', error: '执行异常', stopped: '已停止' }
const explorationLabels = { passed: '已记录', uncertain: '待确认', error: '已中止' }
const reportLoading = ref(false)
const reportError = ref('')
const report = ref(null)
const selectedId = ref(null)
const lastActiveId = ref(null)
const query = ref('')
const onlyIssues = ref(false)
const caseTree = ref(null)
const previewCase = ref(null)
const reportLocation = computed(() => logLocation(report.value))
const interrupted = computed(() => interruptionReason(report.value))
const evidenceOpen = ref(false)
const evidenceUrl = ref('')
let reportRequest = 0
let evidenceRequest = 0

const { changing, cancelTask, deleteResults } = useTaskActions(async (deleted = []) => {
  emit('changed', deleted)
  if (deleted.includes(reportId.value)) reportId.value = null
  else if (reportOpen.value) await loadReport(true)
})

const groups = ref(groupExecutionLogs(null))
let cursor = 0
let fetching = false
const caseRows = computed(() => groups.value.rows)
const currentCase = computed(() => groups.value.active)
const issues = computed(() => caseRows.value.filter(isLogIssue))
const matches = computed(() => matchingLogCases(onlyIssues.value ? issues.value : caseRows.value, query.value))
const selected = computed(() => selectLogGroup(groups.value, selectedId.value ?? (groups.value.exploring?.id || lastActiveId.value)))
const showingTask = computed(() => selected.value.id === taskLogKey)
const showingExploration = computed(() => groups.value.explorations.includes(selected.value))
const taskHasErrors = computed(() => groups.value.task.events.some(event => ['error', 'failed'].includes(event.outcome)))
const navigationRows = computed(() => matches.value.includes(selected.value) ? matches.value : caseRows.value)
const position = computed(() => navigationRows.value.indexOf(selected.value))
const visibleEvents = computed(() => selected.value.events)
const emptyText = computed(() => {
  if (showingTask.value) return '暂无任务日志'
  if (showingExploration.value) return '暂无探索记录'
  if (selected.value.status === 'unstarted') return '该用例未执行，没有步骤记录'
  return selected.value.status === 'pending' ? '该用例等待执行' : '等待节点回传步骤'
})
const assertionIssues = computed(() => visibleEvents.value.filter(event =>
  event.is_result && ['failed', 'uncertain', 'blocked'].includes(event.outcome)))
const canRetry = computed(() => (['completed', 'interrupted'].includes(report.value?.status)
  || (report.value?.status === 'cancelled' && report.value.started_at))
  && caseRows.value.some(item => item.result !== 'passed'))

async function loadReport(silent = false) {
  fetching = true
  const request = ++reportRequest
  if (!silent) reportLoading.value = true
  try {
    // The first claim can upgrade a queued task's frozen script metadata.
    const after = silent && report.value && report.value.status !== 'queued' ? cursor : undefined
    const result = await getAutomationTask(reportId.value, after)
    if (request === reportRequest && reportOpen.value) {
      // Keep the last live case visible between cases and when execution ends.
      if (result.current_case_id) lastActiveId.value = result.current_case_id
      const { events, after_id, ...summary } = result
      if (after_id == null) {
        cursor = 0
        report.value = result
        groups.value = groupExecutionLogs(report.value)
      } else {
        const refreshGroups = events.length || ['current_case_id', 'status', 'stop_case_requested']
          .some(key => summary[key] !== report.value[key])
        for (const [key, value] of Object.entries(summary)) {
          if (typeof value !== 'object' || JSON.stringify(value) !== JSON.stringify(report.value[key])) {
            report.value[key] = value
          }
        }
        for (const event of events) report.value.events.push(event)
        if (refreshGroups) appendExecutionEvents(groups.value, report.value, events)
      }
      for (const event of events) cursor = Math.max(cursor, event.id)
      reportError.value = ''
    }
  } catch (error) {
    if (request === reportRequest && !silent) reportError.value = errorText(error, '加载执行日志失败')
  } finally {
    if (request === reportRequest) {
      reportLoading.value = false
      fetching = false
    }
  }
}

function chooseGroup(id) {
  if (typeof id === 'number' && !matches.value.some(item => item.id === id)) {
    query.value = ''
    onlyIssues.value = false
  }
  selectedId.value = id
}

async function followCurrent() {
  query.value = ''
  onlyIssues.value = false
  selectedId.value = null
  await nextTick()
  caseTree.value?.reveal()
}

watch(() => selected.value.id, () => {
  evidenceOpen.value = false
  closeEvidence()
})

async function stopCase(task, item) {
  changing.value = true
  try {
    await ElMessageBox.confirm(`停止「${task.node_name}」上的「${item.title}」？执行器将继续下一条用例。`,
      '停止当前用例', { type: 'warning', confirmButtonText: '停止用例', cancelButtonText: '返回', confirmButtonClass: 'el-button--danger' })
    await stopAutomationCase(task.id, item.id)
    emit('changed')
    ElMessage.success('已请求停止当前用例')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '停止用例失败'))
  } finally {
    changing.value = false
    if (reportOpen.value && reportId.value === task.id) await loadReport(true)
  }
}

async function retryTask() {
  if (!canRetry.value || changing.value) return
  changing.value = true
  try {
    const id = reportId.value
    const task = await retryAutomationTask(id)
    ElMessage.success('任务已提交')
    if (reportId.value === id) reportId.value = task.id
    emit('changed')
  } catch (error) {
    ElMessage.error(errorText(error, '重跑任务失败'))
  } finally {
    changing.value = false
  }
}

async function openEvidence(event) {
  // Keep evidence on screen even if the next case starts during inspection.
  selectedId.value = selected.value.id
  const id = reportId.value
  const request = ++evidenceRequest
  try {
    const blob = await getAutomationEvidence(id, event.id)
    if (reportId.value !== id || request !== evidenceRequest) return
    closeEvidence()
    evidenceUrl.value = URL.createObjectURL(blob)
    evidenceOpen.value = true
  } catch (error) {
    if (request === evidenceRequest) ElMessage.error(errorText(error, '加载截图失败'))
  }
}

function closeEvidence() {
  evidenceRequest++
  if (evidenceUrl.value) URL.revokeObjectURL(evidenceUrl.value)
  evidenceUrl.value = ''
}

watch(reportId, (id, _, onCleanup) => {
  if (!id) return
  report.value = null
  groups.value = groupExecutionLogs(null)
  selectedId.value = null
  lastActiveId.value = null
  query.value = ''
  onlyIssues.value = false
  reportError.value = ''
  loadReport()
  onCleanup(() => {
    reportRequest++
    previewCase.value = null
    evidenceOpen.value = false
    closeEvidence()
  })
}, { immediate: true })
useVisiblePoll(2000, () => {
  if (reportOpen.value && !fetching && !changing.value && ['queued', 'running', 'cancelling'].includes(report.value?.status)) {
    return loadReport(true)
  }
})
</script>

<style scoped>
:global(body:has(.automation-log-drawer .report-body) .chat-launcher) { visibility: hidden; }
:global(.automation-log-drawer > .el-drawer__header) {
  margin: 0; padding: 16px 20px; align-items: flex-start; border-bottom: 1px solid var(--el-border-color-light);
}
:global(.automation-log-drawer > .el-drawer__body) { display: flex; flex-direction: column; padding: 0; min-height: 0; }
.log-header { min-width: 0; flex: 1; margin-right: 12px; }
.task-toolbar, .task-actions, .report-meta, .log-heading, .switcher, .case-meta, .task-entry {
  display: flex; align-items: center; gap: 8px 12px;
}
.task-toolbar, .task-actions, .report-meta, .case-meta { flex-wrap: wrap; }
h2, h3 { margin: 0; color: var(--el-text-color-primary); line-height: 1.5; font-weight: 600; }
h2 { font-size: 17px; }
.task-name {
  min-width: 0; padding-left: 12px; border-left: 1px solid var(--el-border-color);
  color: var(--el-text-color-regular); font-size: 15px; white-space: nowrap; text-overflow: ellipsis; overflow: hidden;
}
.task-actions { margin-left: auto; font-size: 13px; }
.task-actions .el-button, .case-meta :deep(.el-button) { margin-left: 0; font-size: 13px; }
.task-actions .el-button--danger { color: var(--el-color-danger-dark-2); }
.report-meta, .case-meta, .task-message {
  color: var(--el-text-color-regular); font-size: 13px; line-height: 1.55; overflow-wrap: anywhere;
}
.report-meta { margin-top: 7px; gap: 5px 10px; }
.report-meta .el-tag { color: var(--el-text-color-regular); background: var(--el-fill-color-light); border-color: transparent; }
.report-body { min-height: 0; flex: 1; }
.log-workspace { display: grid; height: 100%; grid-template-columns: minmax(250px, 25%) minmax(0, 1fr); font-size: 14px; }
.log-nav { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid var(--el-border-color-light); }
.preview-case {
  display: inline-grid; place-items: center; flex: 0 0 28px; height: 28px; margin: 0 -6px 0 6px;
  border: 0; border-radius: 4px; cursor: pointer; background: transparent; color: var(--el-text-color-secondary); font-size: 16px;
}
.preview-case:hover, .preview-case:focus-visible, .case-row[aria-current=true] + .preview-case {
  color: var(--el-color-primary);
}
.preview-case:hover, .preview-case:focus-visible { background: var(--el-color-primary-light-8); }
.task-entry {
  padding: 14px 16px; text-align: left; background: transparent; color: var(--el-text-color-regular);
  font: inherit; font-weight: 500; border: 0; border-bottom: 1px solid var(--el-border-color-lighter); cursor: pointer;
}
.task-entry .el-icon { font-size: 16px; }
.task-entry span { margin-left: auto; font-size: 12px; font-weight: 400; }
.task-entry:hover { background: var(--el-fill-color-light); }
.task-entry[aria-pressed=true] { background: var(--el-color-primary-light-9); color: var(--el-color-primary); box-shadow: inset 3px 0 var(--el-color-primary); }
.task-entry:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.explore-filter { padding: 12px 14px 0; }
.log-detail { min-width: 0; min-height: 0; padding: 0 20px 18px; overflow: auto; }
.log-heading {
  position: sticky; top: 0; z-index: 4; background: var(--el-bg-color);
  min-height: 24px; padding: 16px 0 9px; justify-content: space-between;
}
.log-heading h3 { font-size: 15px; overflow-wrap: anywhere; }
.log-heading h3 span { color: var(--el-text-color-secondary); font-size: 13px; font-weight: normal; margin-right: 4px; }
.switcher { flex-shrink: 0; gap: 4px; font-size: 12px; color: var(--el-text-color-regular); font-variant-numeric: tabular-nums; }
.switcher .el-button { width: 24px; height: 24px; }
.case-meta { margin-bottom: 14px; gap: 6px 16px; }
.case-state { display: inline-flex; align-items: center; gap: 4px; }
.task-message { margin: 0 0 14px; white-space: pre-wrap; }
.interruption { margin: 8px 0 0; max-height: 15vh; overflow: auto; }
.interruption strong { color: var(--el-color-danger-dark-2); margin-right: 6px; }
.running { color: var(--el-color-primary-dark-2); }
.passed { color: var(--el-color-success-dark-2); }
.failed, .error { color: var(--el-color-danger-dark-2); }
.uncertain, .incomplete, .blocked, .cancelling { color: var(--el-color-warning-dark-2); }
.step-table { --el-table-header-bg-color: var(--el-fill-color-light); --el-table-header-text-color: var(--el-text-color-regular); font-size: 13px; }
.step-table :deep(.el-table__cell) { padding: 8px 0; }
.step-table :deep(.el-button) { font-size: 13px; }
.step-table :deep(.el-table__empty-block) { min-height: 88px; }
.assertion { margin: 8px 0 12px; border: 1px solid var(--el-border-color-light); border-radius: 4px; font-size: 13px; }
.assertion summary { cursor: pointer; padding: 8px 12px; color: var(--el-text-color-regular); background: var(--el-fill-color-light); }
.comparison { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: 16px; padding: 12px; max-height: 34vh; overflow: auto; }
.comparison p { margin: 6px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.evidence-image { display: block; max-width: 100%; max-height: 72vh; margin: auto; }

@media (max-width: 760px) {
  :global(.automation-log-drawer > .el-drawer__header) { padding: 12px 14px; }
  .task-toolbar { gap: 6px 8px; }
  .task-actions { margin-left: 0; }
  .report-meta { font-size: 12px; }
  .log-workspace { display: block; height: auto; }
  .log-nav { border-right: none; border-bottom: 1px solid var(--el-border-color-light); }
  .log-nav :deep(.case-list) { flex: none; height: 162px; }
  .log-detail { padding-inline: 14px; overflow: visible; }
  .log-heading { flex-wrap: wrap; }
  .task-entry { padding-block: 9px; }
}
</style>

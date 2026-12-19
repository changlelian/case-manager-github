<template>
  <el-card shadow="never" class="reports">
    <template #header>
      <div class="toolbar">
        <h1>测试报告</h1>
        <el-select v-model="filters.project" clearable filterable placeholder="全部项目" aria-label="筛选项目" @change="load(1)">
          <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
        <el-select v-model="filters.status" clearable placeholder="全部状态" aria-label="筛选状态" @change="load(1)">
          <el-option v-for="s in states" :key="s" :value="s" :label="s === 'cancelled' ? '已停止' : statuses[s].label" />
        </el-select>
        <el-input v-model="search" clearable placeholder="任务名称、计划或节点" aria-label="搜索执行记录"
          @clear="submitSearch" @keyup.enter="submitSearch" />
        <el-button type="primary" :icon="Search" @click="submitSearch">查询</el-button>
        <div class="report-actions">
          <el-button type="danger" plain :icon="Delete" :disabled="!batch.count || loading || batch.busy"
            @click="batch.confirmDelete">{{ batch.buttonLabel }}</el-button>
          <el-button :icon="Refresh" @click="load(page)">刷新</el-button>
        </div>
      </div>
    </template>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-table v-loading="loading" :data="rows" row-key="id" border stripe empty-text="暂无执行记录">
      <BatchSelectionColumn :batch="batch" />
      <el-table-column label="执行编号" width="88" align="center">
        <template #default="{ row }">#{{ row.id }}</template>
      </el-table-column>
      <el-table-column label="任务名称 / 执行计划" min-width="192">
        <template #default="{ row }">
          <div class="name" :title="row.name">{{ row.name }}</div>
          <div v-if="row.plan_name" class="secondary" :title="row.plan_name">{{ row.plan_name }} · R{{ row.plan_revision }}</div>
        </template>
      </el-table-column>
      <el-table-column label="项目 / 执行库版本" min-width="158">
        <template #default="{ row }">
          <div class="name" :title="row.project_name">{{ row.project_name }}</div>
          <div class="secondary" :title="row.version_name">{{ row.version_name }}</div>
        </template>
      </el-table-column>
      <el-table-column label="执行节点" prop="node_name" min-width="96" show-overflow-tooltip />
      <el-table-column label="开始时间" width="168">
        <template #default="{ row }">{{ new Date(row.started_at).toLocaleString('zh-CN', { hour12: false }) }}</template>
      </el-table-column>
      <el-table-column label="耗时" width="102" align="center">
        <template #default="{ row }">{{ duration(row) }}</template>
      </el-table-column>
      <el-table-column label="任务状态" width="100" align="center">
        <template #default="{ row }"><AutomationStatus :status="row.status" started /></template>
      </el-table-column>
      <el-table-column label="用例结果" min-width="108">
        <template #default="{ row }">
          <div class="counts">
            <span v-if="row.passed" class="pass">{{ row.passed }} 通过</span>
            <span v-if="row.failed" class="fail">{{ row.failed }} 失败</span>
            <span v-if="row.uncertain" class="error">{{ row.uncertain }} 无法确认</span>
            <span v-if="row.blocked" class="error">{{ row.blocked }} 阻塞</span>
            <span v-if="row.errors" class="error">{{ row.errors }} 异常</span>
            <span v-if="row.stopped">{{ row.stopped }} 停止</span>
            <span v-if="remaining(row)">{{ remaining(row) }} {{ row.finished_at ? '无结果' : '未完成' }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="测试结果" fixed="right" width="112">
        <template #default="{ row }">
          <div class="result-actions">
            <el-tooltip :content="row.case_count > 1 ? '测试报告 · 用例列表' : row.has_native ? '测试报告' : row.has_events ? '测试报告（日志回放）' : '暂无测试报告'" placement="top">
              <span>
                <el-button link type="primary" :icon="DataAnalysis" aria-label="查看测试报告"
                  :disabled="row.case_count <= 1 && !row.has_native && !row.has_events" @click="open(row)" />
              </span>
            </el-tooltip>
            <el-tooltip content="执行日志" placement="top">
              <el-button link type="primary" :icon="Tickets" aria-label="查看执行日志" @click="logId = row.id" />
            </el-tooltip>
          </div>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="total > pageSize" :current-page="page" :page-size="pageSize" :total="total"
      layout="total, prev, pager, next" @update:current-page="load" />
  </el-card>

  <AutomationLogDrawer v-model="logId" @changed="load(page, true)" />

  <el-dialog v-model="visible" :fullscreen="caseId != null" width="min(1120px, 96vw)" align-center
    destroy-on-close append-to-body class="midscene-dialog" title="测试报告" @close="release">
    <template #header>
      <div class="toolbar viewer-heading">
        <el-button v-if="current && hasIndex" :icon="ArrowLeft" @click="backToIndex">返回用例列表</el-button>
        <h2>{{ current ? 'Midscene.js 测试报告' : '测试报告' }}</h2>
        <strong>#{{ run.id }}　{{ run.name }}</strong>
        <template v-if="current">
          <el-select v-if="hasIndex" :model-value="caseId" filterable aria-label="选择用例" @change="showCase">
            <el-option v-for="c in cases" :key="c.id" :label="(c.id && !c.exploration ? '#' + c.id + '　' : '') + c.title"
              :disabled="!c.native && !c.event_count" :value="c.id" />
          </el-select>
          <span v-else>{{ current.id ? '#' + current.id : '' }} {{ current.title }}</span>
          <CaseOutcome v-if="current.id && !current.exploration" :status="current.outcome" />
          <span v-if="current.exploration" class="hint">探索发现仅供复核，不计入用例结果</span>
          <span v-if="hint" class="hint">{{ hint }}</span>
        </template>
      </div>
    </template>
    <div v-loading="viewLoading" class="viewer" element-loading-text="正在加载测试报告">
      <ReportCaseList v-if="cases.length && hasIndex" v-show="caseId == null" :key="run.id"
        :entries="cases" :run="run" :selected-id="caseId" @open="showCase" />
      <el-result v-if="viewError" icon="warning" :title="viewError">
        <template #extra>
          <el-button @click="current ? showCase(caseId) : open(run)">重新加载</el-button>
        </template>
      </el-result>
      <iframe v-if="html" :key="caseId" :srcdoc="html" sandbox="allow-scripts" allowfullscreen referrerpolicy="no-referrer"
        title="Midscene.js 测试报告" @load="viewLoading = false" />
    </div>
  </el-dialog>
</template>

<script setup>
import { useVisiblePoll } from './useVisiblePoll'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ArrowLeft, DataAnalysis, Delete, Refresh, Search, Tickets } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import { batchDeleteReports, getAutomationReports, getCaseReport, getReportCases } from '@/api/automationTasks'
import BatchSelectionColumn from './BatchSelectionColumn.vue'
import { pageAfterDelete, useBatchDelete } from './useBatchDelete'
import { canDelete } from './useTaskActions'
import AutomationStatus, { statuses } from './AutomationStatus.vue'
import AutomationLogDrawer from './AutomationLogDrawer.vue'
import CaseOutcome from './CaseOutcome.vue'
import ReportCaseList from './ReportCaseList.vue'
import { replayInfo, reportDocument } from './midsceneReport'

const logId = ref(null)
const states = ['running', 'cancelling', 'completed', 'cancelled', 'interrupted']
const filters = reactive({ project: '', status: '', search: '' })
const search = ref('')
const projects = ref([])
const rows = ref([])
const loading = ref(false)
const error = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const batch = useBatchDelete(rows, {
  label: '测试报告',
  warning: '所选执行的全部用例报告和回放将永久删除，自动执行记录、日志和截图会保留。',
  disabledReason: row => canDelete(row) ? '' : '任务结束后才能删除测试报告',
  remove: batchDeleteReports,
  reload: removed => load(pageAfterDelete(page.value, total.value, removed.length, pageSize)),
})
let requestId = 0
let fetching = false

function duration(row) {
  if (!row.finished_at) return '—'
  const seconds = Math.max(0, Math.round((Date.parse(row.finished_at) - Date.parse(row.started_at)) / 1000))
  return seconds < 60 ? seconds + ' 秒' : Math.floor(seconds / 60) + ' 分 ' + seconds % 60 + ' 秒'
}
const remaining = row => row.case_count - row.passed - row.failed - (row.uncertain || 0) - (row.blocked || 0) - row.errors - row.stopped

function submitSearch() {
  filters.search = search.value.trim()
  load(1)
}
async function load(number, silent = false) {
  fetching = true
  const id = ++requestId
  if (!silent) {
    batch.clear()
    loading.value = true
  }
  try {
    const data = await getAutomationReports({ ...filters, page: number, page_size: pageSize })
    if (id !== requestId) return
    rows.value = data.results
    total.value = data.count
    page.value = number
    error.value = ''
  } catch (e) {
    if (id !== requestId) return
    if (number > 1 && e.response?.status === 404) return load(1)
    error.value = '加载测试报告失败，请刷新重试'
  } finally {
    if (id === requestId) {
      fetching = false
      loading.value = false
    }
  }
}

const visible = ref(false)
const run = ref(null)
const cases = ref([])
const caseId = ref(null)
const current = computed(() => cases.value.find(c => c.id === caseId.value))
const hasIndex = ref(false)
const html = ref('')
const hint = ref('')
const viewLoading = ref(false)
const viewError = ref('')
let controller
let viewRequest = 0
let refreshingIndex = false

function release() {
  viewRequest++
  controller?.abort()
  viewLoading.value = false
  html.value = ''
  hint.value = ''
  viewError.value = ''
}
async function open(row) {
  release()
  const id = viewRequest
  run.value = row
  cases.value = []
  caseId.value = null
  visible.value = true
  viewLoading.value = true
  try {
    const list = await getReportCases(row.id)
    if (id !== viewRequest) return
    if (!list.length) throw new Error()
    // Keep the entry point stable if polling makes a pending report available.
    hasIndex.value = list.length > 1 || (!list[0].native && !list[0].event_count)
    cases.value = list
    viewLoading.value = false
    if (!hasIndex.value) await showCase(list[0].id)
  } catch {
    if (id === viewRequest) {
      viewLoading.value = false
      viewError.value = '未找到执行记录，请刷新列表'
    }
  }
}
async function refreshIndex() {
  if (refreshingIndex || caseId.value != null || viewLoading.value ||
      !cases.value.some(c => ['pending', 'running', 'cancelling'].includes(c.outcome))) return
  const id = viewRequest
  refreshingIndex = true
  try {
    const list = await getReportCases(run.value.id)
    if (id === viewRequest) cases.value = list
  } catch {
    // Keep the current list usable while the next poll retries.
  } finally {
    refreshingIndex = false
  }
}

function backToIndex() {
  release()
  caseId.value = null
  refreshIndex()
}

async function showCase(selectedId) {
  release()
  caseId.value = selectedId
  const id = viewRequest
  viewLoading.value = true
  controller = new AbortController()
  try {
    const [template, data] = await Promise.all([
      import('virtual:midscene-report'),
      getCaseReport(run.value.id, caseId.value, controller.signal),
    ])
    if (id !== viewRequest) return
    hint.value = replayInfo(data).label
    const document = await reportDocument(template.default, template.version, data, current.value.title)
    if (id === viewRequest) html.value = document
  } catch {
    if (id === viewRequest) {
      viewLoading.value = false
      viewError.value = '报告加载失败，请重新加载或查看执行日志'
    }
  }
}

onMounted(async () => {
  load(1)
  try {
    for (let n = 1; ; n++) {
      const data = await getProjects({ page: n, page_size: 100 })
      projects.value.push(...data.results)
      if (!data.next) break
    }
  } catch {
    error.value = '加载项目列表失败'
  }
})
useVisiblePoll(5000, resumed => {
  if (logId.value) return
  if (visible.value) return refreshIndex()
  if (!batch.busy && !fetching && (resumed || rows.value.some(row => !row.finished_at))) return load(page.value, true)
})
onUnmounted(() => {
  release()
})
</script>

<style scoped>
.reports :deep(.el-card__header) { padding: 14px 18px; }
.toolbar, .counts { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
.toolbar h1, .toolbar h2 { font-size: 18px; margin: 0; }
.toolbar .el-select { width: 154px; }
.toolbar .el-input { width: 224px; }
.report-actions { margin-left: auto; }
.el-pagination { justify-content: flex-end; margin-top: 12px; }
.counts { gap: 3px 10px; font-variant-numeric: tabular-nums; }
.result-actions, .result-actions > span { display: flex; align-items: center; gap: 10px; }
.result-actions .el-button { font-size: 17px; padding: 4px; }
.name, .secondary { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.secondary { color: var(--el-text-color-secondary); font-size: 12px; line-height: 18px; }
.pass { color: var(--el-color-success-dark-2); }
.fail { color: var(--el-color-danger-dark-2); }
.error { color: var(--el-color-warning-dark-2); }
.viewer-heading { padding-right: 34px; }
.viewer-heading .el-select { width: min(400px, 75vw); }
.viewer-heading strong { font-size: 14px; overflow-wrap: anywhere; }
.hint { font-size: 13px; color: var(--el-text-color-regular); }
:global(.el-dialog.midscene-dialog) { padding: 0; }
:global(.el-dialog.midscene-dialog.is-fullscreen) { display: flex; flex-direction: column; }
:global(.midscene-dialog .el-dialog__header) { padding: 14px 20px; border-bottom: 1px solid var(--el-border-color); }
:global(.midscene-dialog .el-dialog__body) { flex: 1; min-height: 0; padding: 0; }
.viewer { min-height: 180px; }
.viewer, iframe { display: block; border: none; width: 100%; height: 100%; }
</style>

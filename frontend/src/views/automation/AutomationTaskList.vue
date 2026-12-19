<template>
  <el-card shadow="never" class="automation-card">
    <template #header>
      <div class="task-toolbar">
        <h1>自动执行</h1>
        <el-select v-model="filters.project" clearable filterable placeholder="全部项目" aria-label="筛选项目" @change="refreshList">
          <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
        </el-select>
        <el-select v-model="filters.status" clearable placeholder="全部状态" aria-label="筛选状态" @change="refreshList">
          <el-option v-for="(item, value) in statuses" :key="value" :label="value === 'cancelled' ? '已取消 / 已停止' : item.label" :value="value" />
        </el-select>
        <div class="task-actions">
          <el-button type="danger" plain :icon="Delete" :disabled="!selectedRows.length || loading || changing"
            @click="deleteResults(selectedRows, true)">
            批量删除{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
          </el-button>
          <el-button :icon="Refresh" @click="loadTasks()">刷新</el-button>
          <el-button :icon="Tickets" @click="router.push({ name: 'AutomationPlanList' })">从计划执行</el-button>
          <el-button type="primary" :icon="Plus" :loading="loadingForm" @click="openForm()">新建任务</el-button>
        </div>
      </div>
    </template>
    <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="load-error" />
    <el-table v-loading="loading" :data="tasks" row-key="id" border stripe empty-text="暂无自动化任务">
      <el-table-column width="46" align="center" fixed="left">
        <template #header>
          <el-checkbox aria-label="全选本页已结束的执行记录" :disabled="!finishedRows.length || changing"
            :model-value="!!finishedRows.length && selectedRows.length === finishedRows.length"
            :indeterminate="selectedRows.length > 0 && selectedRows.length < finishedRows.length" @change="selectAll" />
        </template>
        <template #default="{ row }">
          <el-checkbox :aria-label="`选择执行记录 ${row.name} #${row.id}`" :disabled="!canDelete(row) || changing"
            :model-value="checkedIds.has(row.id)" @change="toggleRow(row.id, $event)" />
        </template>
      </el-table-column>
      <el-table-column prop="name" label="任务名称" min-width="134" show-overflow-tooltip />
      <el-table-column label="执行计划" min-width="112" show-overflow-tooltip>
        <template #default="{ row }">{{ row.plan_name ? `${row.plan_name} · R${row.plan_revision}` : '—' }}</template>
      </el-table-column>
      <el-table-column prop="project_name" label="项目" min-width="108" show-overflow-tooltip />
      <el-table-column prop="version_name" label="执行库版本" min-width="110" show-overflow-tooltip />
      <el-table-column label="节点" min-width="92" show-overflow-tooltip>
        <template #default="{ row }">{{ row.node_name }}{{ row.android_package ? ' · Android' : '' }}</template>
      </el-table-column>
      <el-table-column label="用例进度" width="90" align="center">
        <template #default="{ row }">{{ row.result_count }} / {{ row.case_count }}</template>
      </el-table-column>
      <el-table-column label="状态" width="104" align="center">
        <template #default="{ row }">
          <el-tooltip v-if="row.status === 'interrupted'" :content="interruptionReason(row)" placement="top" :show-after="200"
            :popper-style="{ maxWidth: '400px', overflowWrap: 'anywhere' }">
            <span tabindex="0"><AutomationStatus :status="row.status" :started="!!row.started_at" /></span>
          </el-tooltip>
          <AutomationStatus v-else :status="row.status" :started="!!row.started_at" />
        </template>
      </el-table-column>
      <el-table-column label="开始时间" width="166">
        <template #default="{ row }">{{ formatTime(row.started_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="92" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" :icon="View" title="查看执行日志" aria-label="查看执行日志" @click="logId = row.id" />
          <el-button v-if="canDelete(row)" link type="danger" :icon="Delete" :disabled="changing"
            title="删除执行结果" aria-label="删除执行结果" @click="deleteResults([row])" />
          <el-button v-if="row.status === 'queued'" link type="danger" :icon="CircleClose"
            title="取消任务" aria-label="取消任务" :disabled="changing" @click="cancelTask(row)" />
          <el-tooltip v-if="row.status === 'running'" content="停止任务" placement="top">
            <el-button link type="danger" :icon="SwitchButton" aria-label="停止任务" :disabled="changing" @click="cancelTask(row)" />
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="total > pageSize" :current-page="page" :page-size="pageSize" :total="total" layout="total, prev, pager, next"
      class="task-pages" @update:current-page="changePage" />
  </el-card>

  <AutomationTaskForm v-model="formOpen" :projects="projects" :nodes="nodes" :initial="initial"
    :refreshing-nodes="refreshingNodes" @created="onCreated" @refresh-nodes="refreshNodes" />

  <AutomationLogDrawer v-model="logId" @changed="afterTaskChange" />
</template>

<script setup>
import { useVisiblePoll } from './useVisiblePoll'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleClose, Delete, Plus, Refresh, SwitchButton, Tickets, View } from '@element-plus/icons-vue'
import { getPlan } from '@/api/automationPlans'
import { ElMessage } from 'element-plus'
import { getAutomationNodes, getAutomationTasks } from '@/api/automationTasks'
import { getProjects } from '@/api/projects'
import AutomationTaskForm from './AutomationTaskForm.vue'
import AutomationStatus, { statuses } from './AutomationStatus.vue'
import { interruptionReason } from './executionLogs'
import AutomationLogDrawer from './AutomationLogDrawer.vue'
import { canDelete, errorText, useTaskActions } from './useTaskActions'

const route = useRoute()
const router = useRouter()
const projects = ref([])
const nodes = ref([])
const tasks = ref([])
const total = ref(0)
const pageSize = 20
const page = ref(1)
const checkedIds = ref(new Set())
const finishedRows = computed(() => tasks.value.filter(canDelete))
const selectedRows = computed(() => finishedRows.value.filter(row => checkedIds.value.has(row.id)))
const filters = reactive({ project: '', status: '' })
const loading = ref(false)
const loadingForm = ref(false)
const refreshingNodes = ref(false)
const loadError = ref('')
const formOpen = ref(false)
const initial = ref(null)
const logId = ref(null)
const { changing, cancelTask, deleteResults } = useTaskActions(afterTaskChange)
let listRequest = 0
let fetching = false
let versions = {}

function formatTime(value) {
  return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'
}

async function loadProjects() {
  const result = []
  for (let number = 1; ; number += 1) {
    const response = await getProjects({ page: number, page_size: 100 })
    result.push(...response.results)
    if (!response.next) break
  }
  projects.value = result
}

async function loadTasks(silent = false) {
  fetching = true
  const request = ++listRequest
  if (!silent) loading.value = true
  try {
    const data = await getAutomationTasks({
      known: silent ? Object.values(versions).join(',') : '',
      page: page.value, page_size: pageSize, project: filters.project || undefined, status: filters.status || undefined,
    })
    if (request === listRequest) {
      versions = data.versions ?? {}
      if (!data.ids) tasks.value = data.results
      else {
        const byId = new Map(tasks.value.map(row => [row.id, row]))
        for (const row of data.results) {
          if (byId.has(row.id)) Object.assign(byId.get(row.id), row)
          else byId.set(row.id, row)
        }
        if (tasks.value.length !== data.ids.length || data.ids.some((id, i) => tasks.value[i].id !== id)) {
          tasks.value = data.ids.map(id => byId.get(id))
        }
      }
      for (const id of checkedIds.value) {
        if (!finishedRows.value.some(row => row.id === id)) checkedIds.value.delete(id)
      }
      total.value = data.count
      loadError.value = ''
    }
  } catch (error) {
    if (request === listRequest && error.response?.status === 404 && page.value > 1) {
      return changePage(1)
    }
    if (request === listRequest && !silent) loadError.value = errorText(error, '加载任务失败')
  } finally {
    if (request === listRequest) {
      fetching = false
      loading.value = false
    }
  }
}

function refreshList() {
  return changePage(1)
}

function changePage(number) {
  checkedIds.value.clear()
  page.value = number
  return loadTasks()
}

function selectAll(checked) {
  checkedIds.value = new Set(checked ? finishedRows.value.map(row => row.id) : [])
}

function toggleRow(id, checked) {
  if (checked) checkedIds.value.add(id)
  else checkedIds.value.delete(id)
}

async function afterTaskChange(deleted = []) {
  for (const id of deleted) checkedIds.value.delete(id)
  const lastPage = Math.max(1, Math.ceil((total.value - deleted.length) / pageSize))
  if (page.value > lastPage) await changePage(lastPage)
  else await loadTasks(true)
}

async function openForm(selection = null) {
  if (loadingForm.value) return
  loadingForm.value = true
  try {
    const [availableNodes] = await Promise.all([getAutomationNodes(), projects.value.length ? null : loadProjects()])
    nodes.value = availableNodes
    initial.value = selection
    formOpen.value = true
  } catch (error) {
    ElMessage.error(errorText(error, '加载执行配置失败'))
  } finally {
    loadingForm.value = false
  }
}

async function refreshNodes() {
  if (refreshingNodes.value) return
  refreshingNodes.value = true
  try {
    nodes.value = await getAutomationNodes()
  } catch (error) {
    ElMessage.error(errorText(error, '刷新节点失败'))
  } finally {
    refreshingNodes.value = false
  }
}

async function openFromCases() {
  if (route.query.create !== '1') return
  if (route.query.plan) {
    const id = Number(route.query.plan)
    await router.replace({ name: 'AutomationTaskList' })
    try {
      const plan = await getPlan(id)
      if (plan.status !== 'approved') return ElMessage.warning('计划已变更，请先更新并审核。')
      await openForm({ project: plan.project, version: plan.version, plan })
    } catch (error) {
      ElMessage.error(errorText(error, '加载执行计划失败'))
    }
    return
  }
  const selection = { project: Number(route.query.project), version: Number(route.query.version),
    cases: [route.query.cases ?? []].flat().map(Number).filter(id => Number.isSafeInteger(id) && id > 0).slice(0, 30) }
  await router.replace({ name: 'AutomationTaskList' })
  await openForm(selection)
}

function onCreated(task) {
  if (task.tasks) {
    ElMessage.success(`已向 ${task.tasks.length} 个节点提交任务，可分别查看执行日志`)
    filters.status = ''
    filters.project = task.tasks[0].project
    refreshList()
    return
  }
  ElMessage.success('任务已提交')
  refreshList()
  logId.value = task.id
}

onMounted(() => {
  if (route.query.create !== '1') loadProjects().catch(error => ElMessage.error(errorText(error, '加载项目失败')))
  loadTasks()
  openFromCases()
  const initialLog = Number(route.query.log)
  if (Number.isSafeInteger(initialLog) && initialLog > 0) {
    logId.value = initialLog
    router.replace({ name: 'AutomationTaskList' })
  }
})
useVisiblePoll(2000, () => {
  if (!fetching && !changing.value && !logId.value && !formOpen.value) return loadTasks(true)
})
watch(() => route.query.create, openFromCases)
watch(logId, id => { if (!id && !fetching && !document.hidden) loadTasks(true) })
</script>

<style scoped>
.automation-card :deep(.el-card__header) { padding: 14px 18px; }
.automation-card .el-checkbox { height: 24px; vertical-align: middle; }
.task-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; }
h1 { margin: 0; font-size: 18px; }
.task-toolbar > .el-select { width: 154px; }
.task-actions { margin-inline-start: auto; }
.task-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.task-actions .el-button { margin-left: 0; }
.task-pages { justify-content: flex-end; margin-top: 12px; }
.load-error { margin-bottom: 10px; }
</style>

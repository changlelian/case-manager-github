<template>
  <el-card shadow="never" class="plan-card">
    <template #header>
      <div class="toolbar">
        <h1>执行计划</h1>
        <el-select v-model="filters.project" clearable filterable placeholder="全部项目" aria-label="筛选项目"
          @change="filters.version = null; refresh()">
          <el-option v-for="item in projects" :key="item.id" :value="item.id" :label="item.name" />
        </el-select>
        <el-select v-model="filters.version" clearable filterable :disabled="!filters.project"
          placeholder="全部用例版本" aria-label="筛选用例版本" no-data-text="暂无执行库版本" @change="refresh">
          <el-option v-for="item in versions" :key="item.id" :value="item.id" :label="item.name" />
        </el-select>
        <div class="actions">
          <el-button type="danger" plain :icon="Delete" :disabled="!batch.count || loading || opening || batch.busy"
            @click="batch.confirmDelete">{{ batch.buttonLabel }}</el-button>
          <el-button :icon="Refresh" @click="load(true)">刷新</el-button>
          <el-button type="primary" :icon="Plus" :disabled="!projects.length" @click="edit()">新建计划</el-button>
        </div>
      </div>
    </template>
    <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
    <el-table v-loading="loading || opening" :data="plans" row-key="id" border stripe>
      <BatchSelectionColumn :batch="batch" />
      <el-table-column label="计划名称" min-width="174" show-overflow-tooltip>
        <template #default="{ row }">
          <button class="plan-name" type="button" @click="review(row)">{{ row.name }}</button>
        </template>
      </el-table-column>
      <el-table-column prop="project_name" label="项目" min-width="140" show-overflow-tooltip />
      <el-table-column prop="version_name" label="用例版本" min-width="136" show-overflow-tooltip />
      <el-table-column label="模块" min-width="124" show-overflow-tooltip>
        <template #default="{ row }">{{ row.modules.map(name => name || '未分模块').join('、') }}</template>
      </el-table-column>
      <el-table-column label="用例数" prop="case_count" width="80" align="center" />
      <el-table-column label="用例失败后" width="142">
        <template #default="{ row }">{{ failureStrategies[row.failure_strategy ?? 'continue'] }}</template>
      </el-table-column>
      <el-table-column label="解析进度" min-width="142">
        <template #default="{ row }">
          <div class="progress">
            <el-progress :percentage="Math.round(100 * row.parsed_count / row.case_count)" :show-text="false"
              :color="row.status === 'approved' ? 'var(--el-color-success)' : 'var(--el-color-primary)'" />
            <span>{{ row.parsed_count }} / {{ row.case_count }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="审核状态" width="104">
        <template #default="{ row }">
          <el-tag size="small" :type="planStates[row.status].type">{{ planStates[row.status].label }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" fixed="right" width="152" align="left">
        <template #default="{ row }">
          <el-button link type="primary" :icon="View" title="查看计划" aria-label="查看计划" @click="review(row)" />
          <el-button link type="primary" :icon="Edit" title="编辑计划" aria-label="编辑计划" :disabled="!row.version" @click="edit(row)" />
          <el-button v-if="row.status === 'approved'" link type="primary" :icon="VideoPlay" title="创建执行任务"
            aria-label="创建执行任务" @click="run(row)" />
          <el-button v-else link type="primary" :icon="row.status === 'review' ? Checked : DocumentChecked"
            :title="row.status === 'review' ? '审核计划' : '解析用例'"
            :aria-label="row.status === 'review' ? '审核计划' : '解析用例'" @click="review(row)" />
          <el-button link type="danger" :icon="Delete" title="删除计划" aria-label="删除计划" @click="remove(row)" />
        </template>
      </el-table-column>
      <template #empty>
        <el-empty :image-size="78" :description="emptyLabel" />
      </template>
    </el-table>
    <el-pagination v-if="total > pageSize" v-model:current-page="page" :page-size="pageSize" :total="total"
      layout="total, prev, pager, next" @current-change="load" />
  </el-card>
  <AutomationPlanForm v-if="editor" ref="planForm" :initial="editor" :projects="projects" @close="editor = null" @saved="saved" />
  <AutomationPlanReview v-if="active" :initial="active" @close="active = null; load()" @run="run"
    @edit="editFromReview" />
  <router-view @saved="caseSaved" />
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Checked, Delete, DocumentChecked, Edit, Plus, Refresh, VideoPlay, View } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import { batchDeletePlans, deletePlan, getPlan, getPlans, planError } from '@/api/automationPlans'
import BatchSelectionColumn from './BatchSelectionColumn.vue'
import { pageAfterDelete, useBatchDelete } from './useBatchDelete'
import { executionVersions, failureStrategies, planStates } from './planUi'
import AutomationPlanForm from './AutomationPlanForm.vue'
import AutomationPlanReview from './AutomationPlanReview.vue'

const router = useRouter()
const filters = reactive({ project: null, version: null })
const projects = ref([])
const versions = computed(() => executionVersions(projects.value, filters.project))
const plans = ref([])
const pageSize = 20
const page = ref(1)
const total = ref(0)
const batch = useBatchDelete(plans, {
  label: '执行计划',
  warning: '计划及其解析内容将永久删除，原用例、已提交的任务和报告会保留。',
  remove: batchDeletePlans,
  reload: removed => {
    page.value = pageAfterDelete(page.value, total.value, removed.length, pageSize)
    return load()
  },
})
const editor = ref(null)
const planForm = ref(null)
const active = ref(null)
const loading = ref(false)
const opening = ref(false)
const loadError = ref('')
const emptyLabel = computed(() => !projects.value.length ? '暂无可用项目' : filters.project
  ? '当前筛选条件下暂无执行计划' : '暂无执行计划，点击「新建计划」选择执行库里的自动化用例')
let request = 0

async function load(refreshProjects = false) {
  batch.clear()
  const key = ++request
  loading.value = true
  loadError.value = ''
  try {
    if (refreshProjects === true || !projects.value.length) {
      const all = []
      for (let number = 1; ; number++) {
        const result = await getProjects({ page: number, page_size: 100 })
        all.push(...result.results)
        if (!result.next) break
      }
      if (request !== key) return
      projects.value = all
      if (!all.some(item => item.id === filters.project)) filters.project = null
      if (!versions.value.some(item => item.id === filters.version)) filters.version = null
    }
    const result = await getPlans({ ...filters, page: page.value, page_size: pageSize })
    if (request !== key) return
    plans.value = result.results
    total.value = result.count
  } catch (error) {
    if (request === key && page.value > 1 && error.response?.status === 404) return refresh()
    if (request === key) loadError.value = planError(error, '加载执行计划失败')
  } finally {
    if (request === key) loading.value = false
  }
}
function refresh() {
  page.value = 1
  load()
}
async function open(row, target) {
  if (opening.value) return
  opening.value = true
  try {
    target.value = await getPlan(row.id)
  } catch (error) {
    ElMessage.error(planError(error, '加载计划详情失败'))
  } finally {
    opening.value = false
  }
}
function review(row) { open(row, active) }
function edit(row) {
  if (row) open(row, editor)
  else editor.value = { ...filters }
}
function editFromReview(plan) {
  active.value = null
  editor.value = plan
  load()
}
function caseSaved() {
  planForm.value?.refreshCases()
  load()
}
function saved(plan) {
  editor.value = null
  active.value = plan
  if (filters.project && (filters.project !== plan.project || (filters.version && filters.version !== plan.version))) {
    filters.project = plan.project
    filters.version = plan.version
  }
  refresh()
}
function run(row) {
  router.push({ name: 'AutomationTaskList', query: { create: '1', plan: String(row.id) } })
}
async function remove(row) {
  try {
    await ElMessageBox.confirm(`删除计划「${row.name}」？已提交的任务和执行报告会保留。`, '删除执行计划',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    await deletePlan(row.id, row.revision)
    if (plans.value.length === 1 && page.value > 1) page.value--
    ElMessage.success('执行计划已删除')
    load()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(planError(error, '删除失败'))
  }
}
onMounted(load)
</script>

<style scoped>
.plan-card :deep(.el-card__header) { padding: 14px 18px; }
.toolbar, .progress { display: flex; align-items: center; gap: 10px; }
.toolbar { flex-wrap: wrap; }
h1 { font-size: 18px; margin: 0 8px 0 0; }
.toolbar .el-select { width: 190px; }
.actions { margin-left: auto; }
.el-alert { margin-bottom: 12px; }
.progress { font-size: 12px; font-variant-numeric: tabular-nums; }
.el-progress { flex: 1; min-width: 32px; }
.plan-name { padding: 0; background: none; border: none; color: var(--el-color-primary); cursor: pointer; font: inherit; }
.plan-name:hover { text-decoration: underline; }
.el-pagination { justify-content: flex-end; margin-top: 14px; }
</style>

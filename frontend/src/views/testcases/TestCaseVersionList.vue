<template>
  <section class="testcase-version-page">
    <el-card class="version-card" shadow="never">
      <h1 class="page-title">{{ pageTitle }}</h1>
      <div class="project-navigation">
        <label class="navigation-label" for="version-project-filter">按项目筛选</label>
        <el-select
          id="version-project-filter"
          :model-value="projectFilter"
          :empty-values="[null, undefined]"
          :value-on-clear="''"
          :clearable="Boolean(projectFilter)"
          class="project-filter"
          placeholder="搜索项目"
          filterable
          fit-input-width
          @change="selectProject"
        >
          <template #prefix><el-icon><FolderOpened /></el-icon></template>
          <el-option
            v-for="project in projectOptions"
            :key="project.id"
            :label="project.name"
            :value="project.id"
          >
            <div class="project-option">
              <span class="project-option-name">{{ project.name }}</span>
              <span class="project-option-count">{{ project.versionCount }} 个版本</span>
            </div>
          </el-option>
        </el-select>
      </div>

      <el-form class="filter-bar" inline @submit.prevent>
        <el-form-item label="版本号">
          <el-input
            v-model="keyword"
            class="keyword-filter"
            clearable
            :prefix-icon="Search"
            :placeholder="projectFilter ? '当前项目内搜索版本名称' : '搜索版本名称'"
          />
        </el-form-item>
        <el-form-item>
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
        </el-form-item>
        <span class="filter-summary">已显示 {{ filteredRows.length }} 个版本</span>
      </el-form>

      <el-table
        class="version-table"
        border
        scrollbar-always-on
        v-loading="loading"
        :data="filteredRows"
        empty-text="暂无可查看的版本"
        @row-click="openVersion"
      >
        <el-table-column
          v-for="column in visibleColumns"
          :key="column.prop"
          v-bind="column"
        >
          <template #default="{ row }">
            <el-tag v-if="column.prop === 'library'" :type="getVersionLibraryTagType(row.library)" size="small" effect="light">
              {{ getVersionLibraryLabel(row.library) }}
            </el-tag>
            <el-tag v-else-if="column.prop === 'status'" :type="getStatusType(row.status)" size="small">
              {{ getStatusLabel(row.status) }}
            </el-tag>
            <template v-else>{{ row[column.prop] ?? '—' }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="isExecution && canAssign ? 210 : 130" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="View" @click.stop="openVersion(row)">
              {{ isExecution ? '进入执行' : '查看用例' }}
            </el-button>
            <el-button v-if="isExecution && canAssign" link type="primary" :icon="Tickets" @click.stop="openAssignment(row)">
              任务分配
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="page-summary">
        <span>全部测试用例 <strong>{{ formatTotal(libraryTotals?.total) }}</strong> 条</span>
        <span>{{ isExecution ? '执行库' : '基线库' }} <strong>{{ formatTotal(libraryTotals?.[library]) }}</strong> 条</span>
      </div>
    </el-card>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { FolderOpened, Refresh, Search, Tickets, View } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import { getTestCaseLibraryTotals } from '@/api/testcases'
import { toProjectNavigationItems, toTestCaseVersionRows } from '@/composables/testCaseVersionOverview'
import { getVersionLibraryLabel, getVersionLibraryTagType } from '@/composables/versionLibraryLabels'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const projects = ref([])
const libraryTotals = ref(null)
const formatTotal = (count) => count?.toLocaleString('zh-CN') ?? '—'
const projectFilter = ref(String(route.query.project || ''))
const keyword = ref('')
const columns = [
  { prop: 'projectName', label: '项目名称', minWidth: 190, showOverflowTooltip: true },
  { prop: 'library', label: '版本归属', width: 100, align: 'center' },
  { prop: 'versionName', label: '版本号', minWidth: 170, showOverflowTooltip: true },
  { prop: 'caseCount', label: '版本用例数', width: 110, align: 'right' },
  { prop: 'status', label: '状态', width: 100, align: 'center' },
  { prop: 'releaseDate', label: '发布日期', width: 180, align: 'center' },
]
const visibleColumns = computed(() => columns.filter(column => (
  !projectFilter.value || column.prop !== 'projectName'
)))
const props = defineProps({
  library: {
    type: String,
    default: 'case_library',
  },
})
const isExecution = computed(() => props.library === 'dev_library')
const pageTitle = computed(() => (isExecution.value ? '用例执行' : '用例基线'))
const userRole = localStorage.getItem('user_role') || ''
const canAssign = computed(() => ['admin', 'manager'].includes(userRole))

const versionRows = computed(() => toTestCaseVersionRows(projects.value, props.library))
const projectOptions = computed(() => [
  { id: '', name: '全部项目', versionCount: versionRows.value.length },
  ...toProjectNavigationItems(projects.value, props.library).filter(project => project.versionCount > 0),
])
const filteredRows = computed(() => {
  const normalizedKeyword = keyword.value.trim().toLowerCase()

  return versionRows.value.filter(row => (
    (!projectFilter.value || String(row.projectId) === projectFilter.value)
    && (!normalizedKeyword || row.versionName.toLowerCase().includes(normalizedKeyword))
  ))
})

const selectProject = (projectId) => {
  if (projectFilter.value === projectId) return

  projectFilter.value = projectId
  const query = { ...route.query }
  if (projectId) {
    query.project = projectId
  } else {
    delete query.project
  }
  router.replace({ query })
}

const resetFilters = () => {
  keyword.value = ''
  selectProject('')
}

watch(
  () => route.query.project,
  (projectId) => {
    projectFilter.value = String(projectId || '')
  },
)

const getStatusLabel = (status) => ({
  planned: '计划中',
  active: '进行中',
  released: '已发布',
  archived: '已归档',
}[status] || '未设置')

const getStatusType = (status) => ({
  planned: 'info',
  active: 'primary',
  released: 'success',
  archived: 'warning',
}[status] || '')

const fetchProjects = async () => {
  loading.value = true
  try {
    const response = await getProjects({ page_size: 100 })
    projects.value = response.results || []
  } catch (error) {
    console.error(error)
    ElMessage.error('获取版本列表失败')
  } finally {
    loading.value = false
  }
}

const openVersion = (row) => {
  router.push({
    name: 'ProjectTestCaseList',
    params: { projectId: row.projectId },
    query: {
      version: row.versionId,
      library: props.library,
      versionName: `${row.projectName} · ${row.libraryLabel} · ${row.versionName}`,
    },
  })
}

const openAssignment = (row) => {
  router.push({
    name: 'TestCaseExecutionCenter',
    params: { projectId: row.projectId },
    query: {
      version: row.versionId,
      library: props.library,
      versionName: `${row.projectName} · ${row.libraryLabel} · ${row.versionName}`,
    },
  })
}

onMounted(() => {
  fetchProjects()
  getTestCaseLibraryTotals()
    .then(totals => { libraryTotals.value = totals })
    .catch(() => ElMessage.error('获取测试用例总数失败'))
})
</script>

<style scoped>
.testcase-version-page {
  min-width: 0;
}

.page-title {
  flex: none;
  margin: 0;
  color: #303133;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.5;
}

.page-summary,
.filter-summary {
  color: #909399;
  font-size: 13px;
  white-space: nowrap;
}

.page-summary {
  display: flex;
  flex: 0 0 100%;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px 16px;
  padding-top: 12px;
}

.page-summary strong {
  color: #303133;
  font-variant-numeric: tabular-nums;
}

.version-card {
  border: 1px solid #ebeef5;
  border-radius: 5px;
  box-shadow: none;
}

.version-card :deep(.el-card__body) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  column-gap: 16px;
  padding: 0 20px 16px;
}

.project-navigation {
  display: flex;
  flex: 1 1 280px;
  min-width: 0;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
}

.navigation-label {
  flex: 0 0 auto;
  color: #606266;
  font-size: 13px;
  font-weight: 600;
}

.project-filter {
  flex: 1 1 160px;
  max-width: 246px;
  min-width: 0;
}

.project-filter :deep(.el-select__wrapper) {
  min-height: 34px;
  border-radius: 6px;
}

.project-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.project-option-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.project-option-count {
  flex: none;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 14px 0;
}

.filter-bar :deep(.el-form-item) {
  margin: 0;
}

.filter-bar :deep(.el-form-item__label) {
  font-weight: 700;
}

.keyword-filter {
  width: 220px;
}

.version-table {
  --el-table-header-bg-color: #f8f8f9;
  --el-table-header-text-color: #515a6e;
  width: 100%;
  flex: 0 0 100%;
}

.version-table :deep(th.el-table__cell) {
  height: 40px;
  font-size: 13px;
}

.version-table :deep(.el-scrollbar__bar.is-horizontal) {
  height: 8px;
  bottom: 0;
}
.version-table :deep(.el-scrollbar__bar.is-horizontal .el-scrollbar__thumb) {
  --el-scrollbar-opacity: 0.55;
  --el-scrollbar-hover-opacity: 0.8;
}

.version-table :deep(td.el-table__cell) {
  padding-block: 10px;
}

.version-table :deep(.el-table__row) {
  cursor: pointer;
}

.filter-summary {
  margin-left: auto;
}

@media (max-width: 720px) {
  .project-navigation,
  .filter-bar {
    flex: 0 0 100%;
  }

  .version-card :deep(.el-card__body) {
    padding-inline: 12px;
  }

  .page-title {
    margin-top: 12px;
  }

  .filter-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .keyword-filter {
    width: 100%;
  }

  .project-filter {
    max-width: none;
  }

  .filter-summary {
    margin-left: 0;
  }
}
</style>

<template>
  <section class="testcase-version-page">
    <div class="page-heading">
      <div>
        <h1>{{ pageTitle }}</h1>
        <p>{{ pageDescription }}</p>
      </div>
      <span class="page-summary">共 {{ scopedProjectItems.length }} 个项目，{{ versionRows.length }} 个版本</span>
    </div>

    <el-card class="version-card" shadow="never">
      <nav class="project-navigation" aria-label="项目导航">
        <span class="navigation-label">按项目筛选</span>
        <div class="project-tabs">
          <button
            type="button"
            class="project-tab"
            :class="{ active: !projectFilter }"
            @click="selectProject('')"
          >
            全部项目 <em>{{ versionRows.length }}</em>
          </button>
          <button
            v-for="project in scopedProjectItems"
            :key="project.id"
            type="button"
            class="project-tab"
            :class="{ active: projectFilter === project.id }"
            @click="selectProject(project.id)"
          >
            {{ project.name }} <em>{{ project.versionCount }}</em>
          </button>
        </div>
      </nav>

      <div class="filter-bar">
        <el-input
          v-model="keyword"
          class="keyword-filter"
          clearable
          :placeholder="projectFilter ? '当前项目内搜索版本名称' : '搜索版本名称'"
        />
        <span class="filter-summary">已显示 {{ filteredRows.length }} 个版本</span>
      </div>

      <el-table
        v-loading="loading"
        :data="filteredRows"
        style="width: 100%"
        border
        stripe
        empty-text="暂无可查看的版本"
        @row-click="openVersion"
      >
        <el-table-column
          v-if="!projectFilter"
          prop="projectName"
          label="项目名称"
          min-width="190"
          show-overflow-tooltip
        />
        <el-table-column label="版本归属" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="getVersionLibraryTagType(row.library)" effect="light">
              {{ getVersionLibraryLabel(row.library) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="versionName" label="版本号" min-width="170" show-overflow-tooltip />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">
              {{ getStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="发布日期" width="180" align="center">
          <template #default="{ row }">
            {{ row.releaseDate || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="isExecution ? 210 : 150" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openVersion(row)">
              {{ isExecution ? '进入执行' : '查看用例' }}
            </el-button>
            <el-button v-if="isExecution && canAssign" link type="warning" @click.stop="openAssignment(row)">
              任务分配
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getProjects } from '@/api/projects'
import { toProjectNavigationItems, toTestCaseVersionRows } from '@/composables/testCaseVersionOverview'
import { getVersionLibraryLabel, getVersionLibraryTagType } from '@/composables/versionLibraryLabels'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const projects = ref([])
const projectFilter = ref(String(route.query.project || ''))
const keyword = ref('')
const props = defineProps({
  library: {
    type: String,
    default: 'case_library',
  },
})
const isExecution = computed(() => props.library === 'dev_library')
const pageTitle = computed(() => (isExecution.value ? '用例执行' : '用例基线'))
const pageDescription = computed(() => (
  isExecution.value ? '按项目和执行库版本分配、执行测试用例' : '按项目和基线库版本查看、维护测试用例'
))
const userRole = localStorage.getItem('user_role') || ''
const canAssign = computed(() => ['admin', 'manager'].includes(userRole))

const versionRows = computed(() => toTestCaseVersionRows(projects.value, props.library))
const scopedProjectItems = computed(() => (
  toProjectNavigationItems(projects.value, props.library).filter(project => project.versionCount > 0)
))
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

onMounted(fetchProjects)
</script>

<style scoped>
.testcase-version-page {
  padding: 20px;
}

.page-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 16px;
}

.page-heading h1 {
  margin: 0;
  color: #303133;
  font-size: 22px;
  font-weight: 600;
  line-height: 30px;
}

.page-heading p {
  margin: 5px 0 0;
  color: #909399;
  font-size: 14px;
}

.page-summary,
.filter-summary {
  color: #909399;
  font-size: 13px;
  white-space: nowrap;
}

.version-card {
  border: 1px solid #ebeef5;
  border-radius: 5px;
  box-shadow: none;
}

.version-card :deep(.el-card__body) {
  padding: 0;
}

.project-navigation {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 13px 20px 11px;
  border-bottom: 1px solid #ebeef5;
  background: #fff;
}

.navigation-label {
  flex: 0 0 auto;
  color: #606266;
  font-size: 13px;
  font-weight: 600;
}

.project-tabs {
  display: flex;
  flex: 1;
  min-width: 0;
  gap: 16px;
  overflow-x: auto;
  padding: 0 2px 1px;
  scrollbar-width: thin;
}

.project-tab {
  flex: 0 0 auto;
  padding: 6px 0 7px;
  border: 0;
  border-bottom: 2px solid transparent;
  border-radius: 0;
  color: #606266;
  background: transparent;
  font: inherit;
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 0.15s ease, color 0.15s ease;
}

.project-tab:hover {
  color: #409eff;
}

.project-tab.active {
  border-bottom-color: #409eff;
  color: #409eff;
  font-weight: 600;
}

.project-tab em {
  margin-left: 4px;
  color: inherit;
  font-size: 12px;
  font-style: normal;
  opacity: 0.72;
}

.filter-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 60px;
  padding: 11px 20px;
  border-bottom: 1px solid #ebeef5;
  background: #fff;
}

.keyword-filter {
  width: 260px;
}

.keyword-filter :deep(.el-input__wrapper) {
  min-height: 36px;
  border-radius: 4px;
  box-shadow: 0 0 0 1px #dcdfe6 inset;
}

.keyword-filter :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #409eff inset;
}

.filter-summary {
  margin-left: auto;
}

@media (max-width: 720px) {
  .testcase-version-page {
    padding: 16px;
  }

  .page-heading,
  .filter-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .keyword-filter {
    width: 100%;
  }

  .project-navigation {
    align-items: flex-start;
    flex-direction: column;
    gap: 6px;
    padding: 12px 16px 10px;
  }

  .project-tabs {
    width: 100%;
  }

  .filter-summary {
    margin-left: 0;
  }
}
</style>

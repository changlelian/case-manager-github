<template>
  <div class="ai-skill-list">
    <header class="page-header">
      <div>
        <h1>AI 技能管理</h1>
        <p>管理保存在服务器上的 AI 技能规则，修改会同步更新对应的 SKILL.md 文件。</p>
      </div>
      <div class="header-actions">
        <el-button :icon="Refresh" :loading="loading" @click="fetchSkills">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="goToCreate">添加技能</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      class="error-alert"
      type="error"
      :title="errorMessage"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="skill-card">
      <el-table
        v-loading="loading"
        :data="skills"
        empty-text="暂无 AI 技能，请先添加技能。"
        row-key="slug"
        @row-click="goToEdit"
      >
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="scope" label="作用域" width="96" align="center">
          <template #default="scope">
            <el-tag :type="scope.row.scope === 'global' ? 'primary' : 'success'" effect="light">
              {{ scopeLabel(scope.row.scope) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="action" label="动作" min-width="120">
          <template #default="scope">{{ actionLabel(scope.row.action) }}</template>
        </el-table-column>
        <el-table-column prop="priority" label="优先级" width="88" align="center" />
        <el-table-column prop="enabled" label="启用" width="82" align="center">
          <template #default="scope">
            <el-tag :type="scope.row.enabled ? 'success' : 'info'" effect="light">
              {{ scope.row.enabled ? '已启用' : '已禁用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="updated_by" label="更新人" min-width="110" show-overflow-tooltip>
          <template #default="scope">{{ scope.row.updated_by || '—' }}</template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="174" align="center">
          <template #default="scope">{{ formatDate(scope.row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="126" align="center" fixed="right">
          <template #default="scope">
            <el-button link type="primary" @click.stop="goToEdit(scope.row)">编辑</el-button>
            <el-button link type="danger" @click.stop="handleDelete(scope.row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="total > 0" class="pagination-container">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="pageSizes"
          layout="total, sizes, prev, pager, next, jumper"
          :total="total"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Plus, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteAiSkill, getAiSkills } from '@/api/aiSkills'

const router = useRouter()
const loading = ref(false)
const skills = ref([])
const errorMessage = ref('')
const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)
const pageSizes = [20, 50, 100]

const isChineseMessage = value => typeof value === 'string' && /[\u4e00-\u9fff]/.test(value)

const readErrorMessage = (error, fallback) => {
  const responseData = error?.response?.data
  if (isChineseMessage(responseData?.detail)) return responseData.detail
  if (isChineseMessage(responseData?.message)) return responseData.message
  if (isChineseMessage(responseData)) return responseData
  if (responseData && typeof responseData === 'object') {
    const message = Object.values(responseData).flat().find(isChineseMessage)
    if (message) return message
  }
  return fallback
}

const normalizePage = response => {
  if (Array.isArray(response)) return { items: response, total: response.length }
  return {
    items: Array.isArray(response?.results) ? response.results : [],
    total: Number.isFinite(response?.count) ? response.count : 0,
  }
}

const fetchSkills = async () => {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await getAiSkills({ page: currentPage.value, page_size: pageSize.value })
    const page = normalizePage(response)
    skills.value = page.items
    total.value = page.total
  } catch (error) {
    errorMessage.value = readErrorMessage(error, '获取 AI 技能失败，请稍后重试。')
    skills.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

const handleSizeChange = size => {
  pageSize.value = size
  currentPage.value = 1
  fetchSkills()
}

const handlePageChange = page => {
  currentPage.value = page
  fetchSkills()
}

const goToCreate = () => router.push({ name: 'AiSkillCreate' })
const goToEdit = row => router.push({ name: 'AiSkillEdit', params: { slug: row.slug } })

const handleDelete = async row => {
  try {
    await ElMessageBox.confirm(
      `确定删除 AI 技能“${row.name}”吗？对应的 SKILL.md 文件也会被删除，此操作不可恢复。`,
      '删除 AI 技能',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
    await deleteAiSkill(row.slug)
    ElMessage.success('AI 技能已删除')
    if (skills.value.length === 1 && currentPage.value > 1) currentPage.value -= 1
    await fetchSkills()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(readErrorMessage(error, '删除 AI 技能失败，请稍后重试。'))
  }
}

const scopeLabel = scope => scope === 'global' ? '全局约束' : '场景规则'
const actionLabel = action => action === 'fixed_reply' ? '固定回复' : '附加约束'
const formatDate = value => value ? new Date(value).toLocaleString() : '—'

onMounted(fetchSkills)
</script>

<style scoped>
.ai-skill-list { max-width: 1320px; margin: 0 auto; padding: 24px 0 32px; }
.page-header, .header-actions { display: flex; align-items: center; }
.page-header { justify-content: space-between; gap: 16px; margin-bottom: 20px; }
.page-header h1, .page-header p { margin: 0; }
.page-header h1 { color: #1f2d3d; font-size: 20px; font-weight: 600; }
.page-header p { margin-top: 4px; color: #667085; font-size: 13px; }
.header-actions { flex: 0 0 auto; gap: 8px; }
.error-alert { margin-bottom: 16px; }
.skill-card :deep(.el-table__row) { cursor: pointer; }
.pagination-container { display: flex; justify-content: flex-end; margin-top: 20px; }
@media (max-width: 767px) { .ai-skill-list { padding-top: 18px; } .page-header { align-items: flex-start; flex-direction: column; } }
</style>

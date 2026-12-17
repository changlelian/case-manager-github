<template>
  <div class="ai-model-list">
    <el-alert
      v-if="errorMessage"
      class="error-alert"
      type="error"
      :title="errorMessage"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="model-card">
      <template #header>
        <div class="list-header">
          <h1>AI模型管理</h1>
          <div class="list-actions">
            <el-button :icon="Refresh" :loading="loading" @click="fetchModelConfigs">刷新</el-button>
            <el-button type="primary" :icon="Plus" @click="goToCreate">添加模型</el-button>
          </div>
        </div>
      </template>

      <el-table
        v-loading="loading"
        :data="modelConfigs"
        empty-text="暂无模型配置，请先添加模型。"
        row-key="id"
        @row-click="goToEdit"
      >
        <el-table-column prop="name" label="显示名称" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.name }}
            <el-tag v-if="row.api_key_configured === false" type="warning" size="small">需补填 API Key</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="model_identifier" label="模型标识" min-width="160" show-overflow-tooltip />
        <el-table-column label="Midscene 类型" min-width="135" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.resolved_midscene_family">{{ row.resolved_midscene_family }}</span>
            <span v-else class="muted">未识别</span>
          </template>
        </el-table-column>
        <el-table-column prop="base_url" label="服务地址" min-width="220" show-overflow-tooltip />
        <el-table-column prop="timeout_seconds" label="请求超时" width="96" align="center">
          <template #default="scope">{{ scope.row.timeout_seconds }} 秒</template>
        </el-table-column>
        <el-table-column prop="step_timeout_seconds" label="旧版单步超时" width="124" align="center">
          <template #default="{ row }">{{ row.step_timeout_seconds ?? 300 }} 秒</template>
        </el-table-column>
        <el-table-column prop="is_enabled" label="启用" width="82" align="center">
          <template #default="scope">
            <el-tag :type="scope.row.is_enabled ? 'success' : 'info'" effect="light">
              {{ scope.row.is_enabled ? '已启用' : '已禁用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="is_current" label="当前" width="82" align="center">
          <template #default="scope">
            <el-tag v-if="scope.row.is_current" type="primary" effect="light">当前</el-tag>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="174" align="center">
          <template #default="scope">{{ formatDate(scope.row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="178" align="center" fixed="right">
          <template #default="scope">
            <el-button link type="primary" @click.stop="goToEdit(scope.row)">编辑</el-button>
            <el-tooltip :disabled="scope.row.is_enabled" content="请先启用该模型后再设为当前模型。">
              <el-button
                link
                type="primary"
                :disabled="!scope.row.is_enabled"
                @click.stop="handleSetCurrent(scope.row)"
              >
                设为当前
              </el-button>
            </el-tooltip>
            <el-button link type="danger" @click.stop="handleDelete(scope.row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <p class="model-note">Windows 和 Android 执行器领取任务时使用当前模型。平台会将测试截图发给该模型，API Key 仅保存在服务端。</p>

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
import { deleteAiModel, getAiModels, setCurrentAiModel } from '@/api/aiModels'
import { getPageAfterAiModelDeletion, normalizeAiModelPage } from '@/composables/aiModelPagination'

const router = useRouter()
const loading = ref(false)
const modelConfigs = ref([])
const errorMessage = ref('')
const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)
const pageSizes = [20, 50, 100]

const readErrorMessage = (error, fallback) => {
  const responseData = error?.response?.data
  if (typeof responseData?.detail === 'string') return responseData.detail
  if (typeof responseData?.message === 'string') return responseData.message
  if (typeof responseData === 'string') return responseData
  return fallback
}

const fetchModelConfigs = async () => {
  loading.value = true
  errorMessage.value = ''
  try {
    const response = await getAiModels({ page: currentPage.value, page_size: pageSize.value })
    const page = normalizeAiModelPage(response, { currentPage: currentPage.value, pageSize: pageSize.value })
    modelConfigs.value = page.items
    total.value = page.total
  } catch (error) {
    errorMessage.value = readErrorMessage(error, '获取模型配置失败，请稍后重试。')
    modelConfigs.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

const handleSizeChange = size => {
  pageSize.value = size
  currentPage.value = 1
  fetchModelConfigs()
}

const handlePageChange = page => {
  currentPage.value = page
  fetchModelConfigs()
}

const goToCreate = () => router.push({ name: 'AiModelCreate' })

const goToEdit = row => router.push({ name: 'AiModelEdit', params: { id: row.id } })

const handleSetCurrent = async row => {
  if (!row.is_enabled) return

  try {
    await setCurrentAiModel(row.id)
    ElMessage.success('当前模型已更新')
    await fetchModelConfigs()
  } catch (error) {
    ElMessage.error(readErrorMessage(error, '设置当前模型失败，请稍后重试。'))
  }
}

const handleDelete = async row => {
  try {
    await ElMessageBox.confirm(
      `确定删除模型配置“${row.name}”吗？此操作不可恢复。`,
      '删除模型配置',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
    await deleteAiModel(row.id)
    ElMessage.success('模型配置已删除')
    currentPage.value = getPageAfterAiModelDeletion({
      currentPage: currentPage.value,
      pageSize: pageSize.value,
      total: total.value,
    })
    await fetchModelConfigs()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(readErrorMessage(error, '删除模型配置失败，请稍后重试。'))
  }
}

const formatDate = value => value ? new Date(value).toLocaleString() : '—'

onMounted(fetchModelConfigs)
</script>

<style scoped>
.ai-model-list {
  padding-bottom: 32px;
}

.list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
}

.list-header h1 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.list-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.list-actions :deep(.el-button + .el-button) {
  margin-inline-start: 0;
}

.error-alert {
  margin-bottom: 16px;
}

.model-card :deep(.el-table__row) {
  cursor: pointer;
}

.pagination-container {
  display: flex;
  margin-top: 20px;
  overflow-x: auto;
}

.pagination-container :deep(.el-pagination) {
  margin-inline-start: auto;
}

.muted {
  color: #98a2b3;
}
.model-note {
  margin: 12px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
</style>

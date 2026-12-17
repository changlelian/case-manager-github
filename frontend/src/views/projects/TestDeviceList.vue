<template>
  <el-card shadow="never">
    <template #header>
      <div class="page-header">
        <h3>测试设备管理</h3>
        <div class="project-filter">
          <span>所属项目</span>
          <el-select v-model="projectId" aria-label="筛选所属项目" filterable @change="loadDevices">
            <el-option label="全部项目" value="all" />
            <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
          </el-select>
        </div>
        <el-button class="create-device" type="primary" :icon="Plus" :disabled="!projects.length" @click="openEditor()">
          新增设备
        </el-button>
      </div>
    </template>

    <el-table v-loading="loading" :data="devices" row-key="id" border stripe show-overflow-tooltip empty-text="暂无测试设备">
      <el-table-column prop="project_name" label="项目名称" min-width="180" />
      <el-table-column prop="name" label="设备名称" min-width="200" />
      <el-table-column prop="description" label="说明" min-width="240">
        <template #default="{ row }">{{ row.description || '—' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="105" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="row.is_enabled ? 'success' : 'info'">{{ row.is_enabled ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" align="left" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" :icon="Edit" title="编辑" aria-label="编辑" @click="openEditor(row)" />
          <el-button link type="danger" :icon="Delete" title="删除" aria-label="删除" @click="removeDevice(row)" />
        </template>
      </el-table-column>
    </el-table>

    <el-dialog
      v-model="editorVisible"
      :title="editingId ? '编辑测试设备' : '新增测试设备'"
      width="min(500px, calc(100vw - 32px))"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="92px" @submit.prevent="saveDevice">
        <el-form-item label="所属项目" prop="project">
          <el-select v-model="form.project" :disabled="Boolean(editingId)" placeholder="请选择所属项目" filterable>
            <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备名称" prop="name">
          <el-input v-model.trim="form.name" placeholder="请输入设备名称" maxlength="128" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="255" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.is_enabled" aria-label="启用测试设备" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveDevice">保存</el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Delete, Edit, Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getProjects } from '@/api/projects'
import { createTestDevice, deleteTestDevice, getTestDevices, updateTestDevice } from '@/api/testDevices'

const projects = ref([])
const projectId = ref('all')
const devices = ref([])
const loading = ref(false)
const editorVisible = ref(false)
const editingId = ref(null)
const saving = ref(false)
const formRef = ref(null)
const form = reactive({ project: null, name: '', description: '', is_enabled: true })
const rules = {
  project: [{ required: true, message: '请选择所属项目', trigger: 'change' }],
  name: [{ required: true, whitespace: true, message: '请输入设备名称', trigger: 'blur' }]
}
let requestId = 0

function showError(error, fallback) {
  const data = error.response?.data
  const message = typeof data === 'object' && data ? Object.values(data).flat().join('；') : data
  ElMessage.error(message || fallback)
}

async function loadDevices() {
  const current = ++requestId
  loading.value = true
  devices.value = []
  try {
    const response = await getTestDevices(projectId.value === 'all' ? undefined : projectId.value)
    if (current === requestId) devices.value = response
  } catch (error) {
    if (current === requestId) showError(error, '加载测试设备失败')
  } finally {
    if (current === requestId) loading.value = false
  }
}

async function loadProjects() {
  try {
    const items = []
    let page = 1
    let response
    do {
      response = await getProjects({ page, page_size: 100 })
      items.push(...response.results)
      page += 1
    } while (response.next)
    projects.value = items
  } catch (error) {
    showError(error, '加载项目列表失败')
  }
}

function openEditor(device) {
  editingId.value = device?.id ?? null
  Object.assign(form, {
    project: device?.project ?? (projectId.value === 'all' ? null : projectId.value),
    name: device?.name ?? '',
    description: device?.description ?? '',
    is_enabled: device?.is_enabled ?? true
  })
  editorVisible.value = true
}

async function saveDevice() {
  if (saving.value || !formRef.value) return
  saving.value = true
  try {
    if (!await formRef.value.validate().catch(() => false)) return
    const { project, ...fields } = form
    if (editingId.value) await updateTestDevice(editingId.value, fields)
    else await createTestDevice({ project, ...fields })

    editorVisible.value = false
    ElMessage.success('已保存测试设备')
    await loadDevices()
  } catch (error) {
    showError(error, '保存测试设备失败')
  } finally {
    saving.value = false
  }
}

async function removeDevice(device) {
  try {
    await ElMessageBox.confirm(`确定删除“${device.name}”？`, '删除测试设备', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消'
    })
    await deleteTestDevice(device.id)
    ElMessage.success('已删除测试设备')
    await loadDevices()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') showError(error, '删除测试设备失败')
  }
}

onMounted(() => {
  loadProjects()
  loadDevices()
})
</script>

<style scoped>
.page-header { display: flex; align-items: center; flex-wrap: wrap; gap: 12px 20px; }
.page-header h3 { margin: 0; font-size: 18px; }
.project-filter { display: flex; align-items: center; gap: 14px; max-width: 100%; }
.project-filter span { white-space: nowrap; }
.project-filter :deep(.el-select) { width: 280px; min-width: 0; }
.create-device { margin-inline-start: auto; }
</style>

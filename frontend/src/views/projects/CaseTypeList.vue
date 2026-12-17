<template>
  <div class="case-type-page">
    <el-card shadow="never">
      <template #header>
        <div class="page-header">
          <h3>用例类型管理</h3>
          <div class="project-filter">
            <span>所属项目</span>
            <el-select v-model="projectId" placeholder="请选择项目" filterable :disabled="dialogVisible" @change="loadTypes">
              <el-option label="全部项目" :value="ALL_PROJECTS" />
              <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
            </el-select>
          </div>
          <el-button class="create-type" type="primary" :disabled="!projects.length" @click="openCreate">新增类型</el-button>
        </div>
      </template>

      <el-table v-loading="loading" :data="types" border stripe style="width: 100%">
        <el-table-column label="项目名称" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ projectNames.get(row.project) || '—' }}</template>
        </el-table-column>
        <el-table-column prop="name" label="类型名称" min-width="150" />
        <el-table-column prop="code" label="类型代码" min-width="150" />
        <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ row.description || '—' }}</template>
        </el-table-column>
        <el-table-column prop="sort_order" label="排序" width="90" align="center" />
        <el-table-column label="状态" width="120" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_enabled ? 'success' : 'info'" size="small">{{ row.is_enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="默认" width="100" align="center">
          <template #default="{ row }"><el-tag v-if="row.is_default" size="small">默认</el-tag><span v-else>—</span></template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="left" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="Edit" title="编辑" aria-label="编辑" @click="openEdit(row)" />
            <el-button
              v-if="!row.is_default && row.is_enabled"
              link type="primary" :icon="Star" title="设为默认" aria-label="设为默认"
              @click="makeDefault(row)"
            />
            <el-button
              v-if="!row.is_default"
              link
              :type="row.is_enabled ? 'warning' : 'success'"
              :icon="row.is_enabled ? VideoPause : CircleCheck"
              :title="row.is_enabled ? '停用' : '启用'"
              :aria-label="row.is_enabled ? '停用' : '启用'"
              @click="toggleEnabled(row)"
            />
            <el-button
              v-if="!row.is_default"
              link type="danger" :icon="Delete" title="删除" aria-label="删除"
              @click="removeType(row)"
            />
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!projectId" description="选择项目后查看用例类型" />
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑用例类型' : '新增用例类型'" width="500px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="所属项目" prop="project">
          <el-select v-model="form.project" placeholder="请选择所属项目" filterable :disabled="Boolean(editingId)" @change="resetCreateOrder">
            <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="类型名称" prop="name"><el-input v-model="form.name" maxlength="30" show-word-limit /></el-form-item>
        <el-form-item label="类型代码" prop="code">
          <el-input v-model="form.code" maxlength="20" :disabled="Boolean(editingId)" placeholder="小写字母开头，可用数字和下划线" />
        </el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" maxlength="255" :rows="3" /></el-form-item>
        <el-form-item label="排序"><el-input-number v-model="form.sort_order" :min="0" :max="9999" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveType">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { CircleCheck, Delete, Edit, Star, VideoPause } from '@element-plus/icons-vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getProjects } from '@/api/projects'
import { getCaseTypes, createCaseType, updateCaseType, setDefaultCaseType, deleteCaseType } from '@/api/caseTypes'

const ALL_PROJECTS = 'all'
const route = useRoute()
const projects = ref([])
const projectId = ref(null)
const projectNames = computed(() => new Map(projects.value.map(({ id, name }) => [id, name])))
const types = ref([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref(null)
const formRef = ref(null)
const form = reactive({ project: null, name: '', code: '', description: '', sort_order: 0 })
let typeRequestId = 0
const rules = {
  project: [{ required: true, message: '请选择所属项目', trigger: 'change' }],
  name: [{ required: true, whitespace: true, message: '请输入类型名称', trigger: 'blur' }],
  code: [
    { required: true, message: '请输入类型代码', trigger: 'blur' },
    { pattern: /^[a-z][a-z0-9_]*$/, message: '小写字母开头，仅允许小写字母、数字和下划线', trigger: 'blur' },
  ],
}

const showError = (error) => {
  const data = error.response?.data
  const message = typeof data === 'object'
    ? Object.values(data).flat().join('；')
    : data
  ElMessage.error(message || '操作失败')
}

const loadTypes = async () => {
  const requestId = ++typeRequestId
  types.value = []
  if (!projectId.value) {
    loading.value = false
    return
  }
  const selected = projectId.value
  loading.value = true
  try {
    const response = await getCaseTypes(selected)
    if (requestId === typeRequestId && selected === projectId.value) types.value = response.results || response
  } catch (error) {
    if (requestId === typeRequestId) showError(error)
  } finally {
    if (requestId === typeRequestId) loading.value = false
  }
}

onMounted(async () => {
  try {
    const allProjects = []
    let page = 1
    while (true) {
      const response = await getProjects({ page_size: 1000, page })
      allProjects.push(...(response.results || response))
      if (!response.next) break
      page += 1
    }
    projects.value = allProjects
    const requested = Number(route.query.project)
    projectId.value = projects.value.find(project => project.id === requested)?.id || projects.value[0]?.id || null
    await loadTypes()
  } catch (error) {
    showError(error)
  }
})

const openCreate = () => {
  editingId.value = null
  const project = projectId.value === ALL_PROJECTS ? null : projectId.value
  Object.assign(form, { project, name: '', code: '', description: '' })
  resetCreateOrder(form.project)
  dialogVisible.value = true
}

const resetCreateOrder = (project) => {
  form.sort_order = types.value.filter(row => row.project === project).length * 10
}

const openEdit = (row) => {
  editingId.value = row.id
  Object.assign(form, {
    project: row.project,
    name: row.name,
    code: row.code,
    description: row.description,
    sort_order: row.sort_order,
  })
  dialogVisible.value = true
}

const saveType = async () => {
  if (!await formRef.value.validate().catch(() => false)) return
  saving.value = true
  try {
    if (editingId.value) {
      await updateCaseType(editingId.value, { name: form.name, description: form.description, sort_order: form.sort_order })
    } else {
      const payload = { ...form }
      await createCaseType(payload)
      if (projectId.value !== ALL_PROJECTS) projectId.value = payload.project
    }
    dialogVisible.value = false
    ElMessage.success('保存成功')
    await loadTypes()
  } catch (error) {
    showError(error)
  } finally {
    saving.value = false
  }
}

const makeDefault = async (row) => {
  try {
    await setDefaultCaseType(row.id)
    ElMessage.success('已设为默认类型')
    await loadTypes()
  } catch (error) { showError(error) }
}

const toggleEnabled = async (row) => {
  try {
    await updateCaseType(row.id, { is_enabled: !row.is_enabled })
    ElMessage.success(row.is_enabled ? '已停用' : '已启用')
    await loadTypes()
  } catch (error) { showError(error) }
}

const removeType = async (row) => {
  try {
    await ElMessageBox.confirm(`确定删除“${row.name}”？使用中的类型不能删除，可以停用。`, '删除用例类型', { type: 'warning' })
    await deleteCaseType(row.id)
    ElMessage.success('删除成功')
    await loadTypes()
  } catch (error) {
    if (error !== 'cancel') showError(error)
  }
}
</script>

<style scoped>
.case-type-page { padding-bottom: 20px; }
.page-header { display: flex; align-items: center; flex-wrap: wrap; gap: 12px 20px; }
.page-header h3 { margin: 0; font-size: 18px; }
.project-filter { display: flex; align-items: center; gap: 14px; max-width: 100%; }
.project-filter span { white-space: nowrap; }
.project-filter :deep(.el-select) { width: 280px; min-width: 0; }
.create-type { margin-inline-start: auto; }
</style>

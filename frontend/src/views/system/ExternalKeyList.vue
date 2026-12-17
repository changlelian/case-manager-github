<template>
  <section aria-label="外部 API Key 管理">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <h1>API Key 管理</h1>
          <div class="card-actions">
          <el-button :icon="Refresh" :loading="loading" :disabled="deletingId !== null" @click="refresh">刷新</el-button>
            <el-button type="primary" :icon="Plus" :disabled="loading || !projects.length" @click="openIssueDialog">
              签发 Key
            </el-button>
          </div>
        </div>
      </template>

      <el-alert v-if="loadError" class="load-error" type="error" :title="loadError" :closable="false" show-icon />
      <el-alert
        v-else-if="!loading && !projects.length"
        class="load-error"
        type="info"
        title="请先在项目管理中创建项目，再签发 Key。"
        :closable="false"
        show-icon
      />
      <el-table v-loading="loading" :data="rows" empty-text="暂无 API Key" row-key="id" border stripe show-overflow-tooltip>
        <el-table-column prop="name" label="名称" min-width="155" />
        <el-table-column prop="projectNames" label="授权项目" min-width="220" />
        <el-table-column label="Key 前缀" min-width="195">
          <template #default="{ row }"><code>{{ row.prefix }}…</code></template>
        </el-table-column>
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }"><el-tag :type="row.status.type">{{ row.status.label }}</el-tag></template>
        </el-table-column>
        <el-table-column label="到期时间" min-width="160" align="center">
          <template #default="{ row }">{{ row.expires_at ? formatDate(row.expires_at) : '不限' }}</template>
        </el-table-column>
        <el-table-column label="创建时间" min-width="160" align="center">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="最近使用" min-width="160" align="center">
          <template #default="{ row }">{{ formatDate(row.last_used_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="View" title="查看" aria-label="查看" @click="showDetails(row)" />
            <el-button
              link
              type="danger"
              :icon="Delete"
              title="删除"
              aria-label="删除"
              :loading="deletingId === row.id"
              :disabled="deletingId !== null"
              @click="confirmDelete(row)"
            />
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="detailVisible" title="API Key 详情" width="min(520px, calc(100vw - 32px))" destroy-on-close>
      <el-descriptions v-if="detailKey" :column="1" border>
        <el-descriptions-item label="名称">{{ detailKey.name }}</el-descriptions-item>
        <el-descriptions-item label="授权项目">{{ detailKey.projectNames }}</el-descriptions-item>
        <el-descriptions-item label="Key 前缀"><code>{{ detailKey.prefix }}…</code></el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="detailKey.status.type">{{ detailKey.status.label }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="到期时间">{{ detailKey.expires_at ? formatDate(detailKey.expires_at) : '不限' }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detailKey.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="最近使用">{{ formatDate(detailKey.last_used_at) }}</el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="issueVisible"
      title="签发 API Key"
      width="min(520px, calc(100vw - 32px))"
      :close-on-click-modal="false"
      :close-on-press-escape="!submitting"
      :show-close="!submitting"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="名称" prop="name">
          <el-input v-model.trim="form.name" placeholder="例如 用例报表" maxlength="100" />
        </el-form-item>
        <el-form-item label="授权项目" prop="projectIds">
          <el-select v-model="form.projectIds" class="full-width" filterable multiple placeholder="选择允许查询的项目">
            <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="到期时间（可选）" prop="expiresAt">
          <el-date-picker
            v-model="form.expiresAt"
            class="full-width"
            type="datetime"
            placeholder="留空表示长期有效"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="submitting" @click="issueVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">签发</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="tokenVisible"
      title="API Key 已签发"
      width="min(520px, calc(100vw - 32px))"
      :close-on-click-modal="false"
      destroy-on-close
      @close="issuedToken = ''"
    >
      <p class="token-note">Key 明文只在此处显示一次，请复制保存。</p>
      <input ref="tokenInput" class="token-input" aria-label="新签发的 API Key" type="text" :value="issuedToken" readonly />
      <template #footer>
        <el-button @click="tokenVisible = false">关闭</el-button>
        <el-button type="primary" :icon="CopyDocument" @click="copyIssuedKey">复制 Key</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { CopyDocument, Delete, Plus, Refresh, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteExternalKey, getExternalKeys, issueExternalKey } from '@/api/externalKeys'
import { getProjects } from '@/api/projects'

const keys = ref([])
const projects = ref([])
const loading = ref(false)
const loadError = ref('')
const deletingId = ref(null)
const detailVisible = ref(false)
const detailKey = ref(null)
const submitting = ref(false)
const issueVisible = ref(false)
const tokenVisible = ref(false)
const issuedToken = ref('')
const formRef = ref(null)
const tokenInput = ref(null)
const form = reactive({ name: '', projectIds: [], expiresAt: null })
const rules = {
  name: [{ required: true, whitespace: true, message: '请输入名称', trigger: 'blur' }],
  projectIds: [{ type: 'array', required: true, message: '请至少选择一个项目', trigger: 'change' }],
  expiresAt: [{
    validator: (_rule, value, done) => done(value && value <= new Date() ? new Error('请选择将来的时间') : undefined),
    trigger: 'change'
  }]
}

const formatDate = value => value ? new Date(value).toLocaleString() : '—'

function keyStatus(key) {
  if (!key.is_active) return { label: '已停用', type: 'info' }
  if (key.expires_at && Date.parse(key.expires_at) <= Date.now()) return { label: '已过期', type: 'warning' }
  return { label: '有效', type: 'success' }
}

const projectNames = computed(() => new Map(projects.value.map(project => [project.id, project.name])))
const rows = computed(() => keys.value.map(key => ({
  ...key,
  status: keyStatus(key),
  projectNames: key.project_ids.map(id => projectNames.value.get(id) ?? `#${id}`).join('、') || '—'
})))

async function loadProjects() {
  const result = []
  let page = 1
  let response
  do {
    response = await getProjects({ page, page_size: 100 })
    result.push(...response.results)
    page += 1
  } while (response.next)
  projects.value = result
}

function errorMessage(error, fallback) {
  const data = error.response?.data
  return data?.detail || data?.name?.[0] || data?.project_ids?.[0] || data?.expires_at?.[0] || fallback
}

async function refresh() {
  loading.value = true
  loadError.value = ''
  const [keyResult, projectResult] = await Promise.allSettled([getExternalKeys(), loadProjects()])
  if (keyResult.status === 'fulfilled') {
    keys.value = [...keyResult.value.data].reverse()
  } else {
    loadError.value = errorMessage(keyResult.reason, '读取 API Key 列表失败。')
  }
  if (projectResult.status === 'rejected' && !loadError.value) {
    loadError.value = errorMessage(projectResult.reason, '读取项目列表失败。')
  }
  loading.value = false
}

function showDetails(row) {
  detailKey.value = row
  detailVisible.value = true
}

async function confirmDelete(row) {
  if (deletingId.value !== null) return
  try {
    await ElMessageBox.confirm(
      `删除“${row.name}”后，该 Key 将立即失效。`,
      '删除 API Key',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }

  deletingId.value = row.id
  try {
    await deleteExternalKey(row.id)
  } catch (error) {
    if (error.response?.status !== 404) {
      ElMessage.error(errorMessage(error, '删除 API Key 失败。'))
      return
    }
  } finally {
    deletingId.value = null
  }
  keys.value = keys.value.filter(key => key.id !== row.id)
  ElMessage.success('API Key 已删除')
}

function openIssueDialog() {
  Object.assign(form, { name: '', projectIds: [], expiresAt: null })
  issueVisible.value = true
}

async function submit() {
  if (!formRef.value || submitting.value) return
  submitting.value = true
  try {
    if (!await formRef.value.validate().catch(() => false)) return

    const { token, ...key } = await issueExternalKey({
      name: form.name.trim(),
      project_ids: form.projectIds,
      expires_at: form.expiresAt ? form.expiresAt.toISOString() : null
    })
    keys.value = [key, ...keys.value]
    issueVisible.value = false
    issuedToken.value = token
    tokenVisible.value = true
  } catch (error) {
    ElMessage.error(errorMessage(error, '签发 API Key 失败。'))
  } finally {
    submitting.value = false
  }
}

async function copyIssuedKey() {
  if (!issuedToken.value) return
  try {
    await navigator.clipboard.writeText(issuedToken.value)
    ElMessage.success('已复制 Key')
  } catch {
    tokenInput.value?.focus()
    tokenInput.value?.select()
    if (document.execCommand('copy')) ElMessage.success('已复制 Key')
    else ElMessage.info('已选中 Key，请手动复制。')
  }
}

onMounted(refresh)
</script>

<style scoped>
.card-header,
.card-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.card-header {
  justify-content: space-between;
}
.card-header h1 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}
.card-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.load-error {
  margin-bottom: 12px;
}
.full-width {
  width: 100%;
}
.token-note {
  margin: 0 0 12px;
}
.token-input {
  box-sizing: border-box;
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  font-family: monospace;
}
</style>

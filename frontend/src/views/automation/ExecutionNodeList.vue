<template>
  <section aria-label="执行节点管理">
    <el-card shadow="never">
      <template #header>
        <div class="node-toolbar">
          <h1>执行节点</h1>
          <div class="node-filters">
            <el-input v-model="keyword" :prefix-icon="Search" clearable placeholder="搜索节点名称或主机" aria-label="搜索节点名称或主机" />
            <el-select v-model="statusFilter" aria-label="按节点状态筛选">
              <el-option label="全部状态" value="all" />
              <el-option v-for="(item, value) in statusOptions" :key="value" :label="item.label" :value="value" />
            </el-select>
          </div>
          <div class="node-actions">
            <el-button type="danger" plain :icon="Delete" :disabled="!batch.count || loading || batch.busy"
              @click="batch.confirmDelete">{{ batch.buttonLabel }}</el-button>
            <el-button :icon="Refresh" :loading="loading" @click="loadNodes()">刷新</el-button>
            <el-button type="primary" :icon="Plus" @click="openEditor()">新增节点</el-button>
          </div>
        </div>
      </template>

      <el-alert v-if="loadError" class="node-error" type="error" :title="loadError" :closable="false" show-icon />
      <el-table v-loading="loading" :data="filteredNodes" row-key="id" border stripe show-overflow-tooltip>
        <BatchSelectionColumn :batch="batch" />
        <el-table-column prop="name" label="节点名称" min-width="180" />
        <el-table-column label="创建账号" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.creator_name || '未指定（仅管理员）' }}</template>
        </el-table-column>
        <el-table-column label="测试平台" min-width="105">
          <template #default="{ row }">{{ platforms[row.platform] }}</template>
        </el-table-column>
        <el-table-column label="节点上报版本" width="126">
          <template #default="{ row }">
            <span class="node-version" :class="{ reported: row.agent_version }" :title="row.agent_version">{{ nodeVersion(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="statusOptions[row.status].type">{{ statusOptions[row.status].label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="传统自动化" min-width="175">
          <template #default="{ row }">
            <span v-if="row.platform !== 'windows'">—</span>
            <span v-else-if="!row.script_enabled">{{ row.script_commit ? '手动 · ' + row.script_commit.slice(0,8) : '未启用' }}</span>
            <template v-else>
              <el-tooltip :content="scriptStatus(row).detail" placement="top">
                <el-tag size="small" :type="scriptStatus(row).type">{{ scriptStatus(row).label }}</el-tag>
              </el-tooltip>
              <span v-if="row.script_commit" class="node-version"> {{ row.script_commit.slice(0,8) }}</span>
              <div v-if="row.script_target?.repository" class="node-hint">{{ row.script_target.repository }}</div>
            </template>
          </template>
        </el-table-column>
        <el-table-column label="运行位置" min-width="125">
          <template #default="{ row }">{{ locations[row.location] }}</template>
        </el-table-column>
        <el-table-column label="软件启动路径 / 应用包名" min-width="215">
          <template #default="{ row }">{{ row.windows_launch?.path || row.android_package || '—' }}</template>
        </el-table-column>
        <el-table-column label="支持环境" min-width="145">
          <template #default="{ row }">{{ row.environments.map(value => environments[value]).join('、') }}</template>
        </el-table-column>
        <el-table-column label="主机" min-width="140">
          <template #default="{ row }">{{ row.hostname || '—' }}</template>
        </el-table-column>
        <el-table-column label="最近心跳" width="170">
          <template #default="{ row }">{{ formatTime(row.last_seen_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130" align="left" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="Edit" title="编辑" aria-label="编辑" @click="openEditor(row)" />
            <el-button link type="primary" :icon="Download" title="下载执行器与接入信息" aria-label="下载执行器与接入信息"
              :disabled="rotating" @click="showConnection(row)" />
            <el-button
              link
              type="warning"
              :icon="RefreshRight"
              title="更换凭证"
              aria-label="更换凭证"
              :disabled="rotating"
              @click="rotateCredential(row)"
            />
          </template>
        </el-table-column>
        <template #empty>
          {{ keyword || statusFilter !== 'all' ? '没有符合筛选条件的节点' : '暂无执行节点，可新增工作站或服务器。' }}
        </template>
      </el-table>
    </el-card>

    <el-dialog
      v-model="editorVisible"
      :title="editingId ? '编辑执行节点' : '新增执行节点'"
      width="min(580px, calc(100vw - 32px))"
      align-center
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      destroy-on-close
    >
      <el-form ref="formRef" class="node-form" :model="form" :rules="rules" label-position="top" @submit.prevent="saveNode">
        <el-form-item label="节点名称" prop="name">
          <el-input v-model.trim="form.name" maxlength="100" placeholder="例如 激光跟踪测试台" />
        </el-form-item>
        <div class="node-editor-fields">
          <el-form-item label="运行位置" prop="location">
            <el-select v-model="form.location">
              <el-option v-for="(label, value) in locations" :key="value" :label="label" :value="value" />
            </el-select>
          </el-form-item>
          <el-form-item label="测试平台" prop="platform">
            <el-select v-model="form.platform" @change="platformChanged">
              <el-option v-for="(label, value) in platforms" :key="value" :label="label" :value="value" />
            </el-select>
          </el-form-item>
        </div>
        <p v-if="form.platform === 'linux'" class="node-hint">Linux 主机仅上报心跳。使用 Linux 测试手机时，请选择 Android，保存后下载 Linux 版。</p>
        <template v-if="form.platform === 'windows'">
          <el-form-item label="软件启动路径" prop="windows_path">
            <el-input v-model.trim="form.windows_path" clearable maxlength="514" placeholder="例如 D:\应用目录\客户端.exe" />
            <p class="node-hint">填写测试主机上的 EXE 完整路径。留空时，请在测试前手动打开软件。</p>
          </el-form-item>
          <template v-if="form.windows_path">
            <div class="node-editor-fields">
              <el-form-item label="所属项目" prop="windows_project">
                <el-select v-model="form.windows_project" filterable placeholder="选择被测软件所属项目" :loading="loadingProjects">
                  <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
                </el-select>
              </el-form-item>
              <el-form-item label="启动等待时间（秒）" prop="windows_wait">
                <el-input-number v-model="form.windows_wait" :min="0" :max="300" :precision="0" controls-position="right" />
              </el-form-item>
            </div>
            <el-form-item label="传统自动化">
              <el-switch v-model="form.script_enabled" active-text="平台自动同步" aria-label="启用传统自动化" />
              <p v-if="form.script_enabled" class="node-hint">跟随所属项目的已发布脚本，空闲时同步到独立缓存。首次启用请下载 v1.45.0 或以上执行器。未关联的用例在混合模式下由 AI 执行。</p>
            </el-form-item>
            <el-form-item label="启动参数">
              <el-input v-model="form.windows_args" type="textarea" :rows="2" placeholder="可选，每行一个参数。请勿填写密码或密钥。" />
            </el-form-item>
            <el-form-item label="执行结束后">
              <el-radio-group v-model="form.windows_close_after">
                <el-radio :value="false">保持运行</el-radio>
                <el-radio :value="true">关闭本次启动的软件</el-radio>
              </el-radio-group>
            </el-form-item>
          </template>
        </template>
        <template v-if="form.platform === 'android'">
          <el-form-item label="所属项目" prop="android_project" required>
            <el-select v-model="form.android_project" filterable placeholder="选择 Android App 所属项目" :loading="loadingProjects">
              <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="ADB 序列号" prop="android_serial">
            <el-input v-model.trim="form.android_serial" maxlength="128" placeholder="可留空，首次运行执行器时自动识别" />
          </el-form-item>
          <el-form-item label="应用包名" prop="android_package" required>
            <el-input v-model.trim="form.android_package" maxlength="255" placeholder="例如 com.example.app" />
          </el-form-item>
        </template>
        <el-form-item v-if="form.platform === 'android'" label="运行环境">
          <el-radio-group v-model="form.environments[0]">
            <el-radio value="hardware">安卓真机</el-radio>
            <el-radio value="simulator">安卓模拟器</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-else label="支持环境" prop="environments">
          <el-checkbox-group v-model="form.environments">
            <el-checkbox v-for="(label, value) in environments" :key="value" :value="value">{{ label }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item v-if="editingId" label="启用节点">
          <el-switch v-model="form.is_enabled" aria-label="启用节点" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model.trim="form.description" type="textarea" :rows="2" maxlength="255" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveNode">保存</el-button>
      </template>
    </el-dialog>

    <NodeConnectionDialog
      v-if="connectionNode"
      :node="connectionNode"
      :status="statusOptions[connectionNode.status]"
      :credential="credential"
      :rotating="rotating"
      @rotate="rotateCredential(connectionNode)"
      @closed="clearConnection"
    />
  </section>
</template>

<script setup>
import { useVisiblePoll } from './useVisiblePoll'
import { computed, onMounted, reactive, ref } from 'vue'
import { Delete, Download, Edit, Plus, Refresh, RefreshRight, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { batchDeleteNodes, createExecutionNode, getExecutionNodes, rotateExecutionNodeCredential, updateExecutionNode } from '@/api/executionNodes'
import BatchSelectionColumn from './BatchSelectionColumn.vue'
import { useBatchDelete } from './useBatchDelete'
import NodeConnectionDialog from './NodeConnectionDialog.vue'
import { nodeVersion } from './nodeConnection'
import { getProjects } from '@/api/projects'

const locations = { workstation: '本机工作站', server: '服务器' }
const platforms = { windows: 'Windows', linux: 'Linux', android: 'Android' }
const environments = { simulator: '模拟器', hardware: '实机' }
const statusOptions = {
  pending: { label: '待连接', type: 'warning' },
  online: { label: '在线', type: 'success' },
  offline: { label: '离线', type: 'info' },
  disabled: { label: '已停用', type: 'info' },
}
const nodes = ref([])
const keyword = ref('')
const statusFilter = ref('all')
const loading = ref(false)
const loadError = ref('')
const editorVisible = ref(false)
const editingId = ref(null)
const saving = ref(false)
const rotating = ref(false)
const formRef = ref(null)
const connectionId = ref(null)
const connectionNode = computed(() => nodes.value.find(node => node.id === connectionId.value))
const projects = ref([])
const loadingProjects = ref(false)
const credential = ref('')
const form = reactive({})
const rules = {
  name: [{ required: true, whitespace: true, message: '请输入节点名称', trigger: 'blur' }],
  windows_project: [{ required: true, message: '请选择所属项目', trigger: 'change' }],
  windows_wait: [{ type: 'integer', required: true, message: '请输入 0 至 300 秒', trigger: 'blur' }],
  android_project: [{ required: true, message: '请选择所属项目', trigger: 'change' }],
  android_serial: [{ pattern: /^[A-Za-z0-9][A-Za-z0-9._:-]*$/, message: '请输入有效的 ADB 序列号', trigger: 'blur' }],
  android_package: [{ required: true, pattern: /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/, message: '请输入有效的 Android 包名', trigger: 'blur' }],
  environments: [{ type: 'array', required: true, message: '请选择支持的环境', trigger: 'change' }],
}
let fetching = false
let requestId = 0
let revision = 0

const filteredNodes = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  return nodes.value.filter(node => (statusFilter.value === 'all' || node.status === statusFilter.value)
    && [node.name, node.hostname, node.windows_launch?.path, node.android_package, node.android_serial].some(value => value?.toLowerCase().includes(query)))
})
const batch = useBatchDelete(filteredNodes, {
  label: '执行节点',
  warning: '节点凭证将失效，关联的旧版页面和控件记录将永久删除。历史执行记录和测试报告会保留。',
  disabledReason: row => row.has_unfinished_tasks ? '请先完成或取消节点上的任务' : '',
  remove: batchDeleteNodes,
  reload: removed => {
    const ids = new Set(removed.map(node => node.id))
    if (ids.has(connectionId.value)) clearConnection()
    nodes.value = nodes.value.filter(node => !ids.has(node.id))
    return loadNodes()
  },
})
const formatTime = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'

function errorText(error, fallback) {
  const data = error.response?.data
  const message = value => value && typeof value === 'object' ? Object.values(value).map(message).join('；') : value
  return message(data) || fallback
}

async function loadNodes(quiet = false) {
  if (quiet && (fetching || batch.busy)) return
  if (!quiet) batch.clear()
  const request = ++requestId
  const readRevision = revision
  fetching = true
  loading.value = !quiet
  try {
    const data = await getExecutionNodes()
    if (request !== requestId) return
    if (readRevision === revision) {
      nodes.value = data
      if (connectionId.value != null && !connectionNode.value) clearConnection()
    }
    loadError.value = ''
  } catch (error) {
    if (request === requestId) loadError.value = errorText(error, '读取执行节点失败')
  } finally {
    if (request === requestId) {
      fetching = false
      loading.value = false
    }
  }
}

async function loadProjects() {
  if (loadingProjects.value) return
  loadingProjects.value = true
  try {
    const rows = []
    for (let page = 1; ; page++) {
      const result = await getProjects({ page, page_size: 100 })
      rows.push(...result.results)
      if (!result.next) break
    }
    projects.value = rows
  } catch (error) {
    ElMessage.error(errorText(error, '读取项目失败'))
  } finally {
    loadingProjects.value = false
  }
}

function scriptStatus(row) {
  const target = row.script_target
  const error = target?.error || row.script_error
  if (error) return { type: 'warning', label: '同步异常', detail: error }
  const version = row.agent_version?.match(/runner\/(\d+)\.(\d+)/)
  if (version && Number(version[1]) === 1 && Number(version[2]) < 45)
    return { type: 'warning', label: '需升级', detail: '请重新下载 v1.45.0 或以上执行器' }
  const detail = '目标提交 ' + (target?.commit?.slice(0, 8) || '未发布')
  return target?.commit && row.script_commit === target.commit
    ? { type: 'success', label: '已同步', detail }
    : { type: 'info', label: '待同步', detail }
}

function platformChanged(platform) {
  form.script_enabled = false
  form.environments = platform === 'android' ? ['hardware'] : ['simulator']
  if (platform === 'android') form.location = 'server'
  if (platform !== 'linux') loadProjects()
}

function openEditor(node) {
  editingId.value = node?.id ?? null
  Object.assign(form, {
    name: node?.name ?? '',
    location: node?.location ?? 'workstation',
    platform: node?.platform ?? 'windows',
    script_enabled: node?.script_enabled ?? false,
    windows_path: node?.windows_launch?.path ?? '',
    windows_project: node?.windows_project ?? null,
    windows_args: node?.windows_launch?.arguments.join('\n') ?? '',
    windows_wait: node?.windows_launch?.wait_seconds ?? 15,
    windows_close_after: node?.windows_launch?.close_after ?? false,
    android_project: node?.android_project ?? null,
    android_package: node?.android_package ?? '',
    android_serial: node?.android_serial ?? null,
    environments: node ? [...node.environments] : ['simulator'],
    description: node?.description ?? '',
    is_enabled: node?.is_enabled ?? true,
  })
  if (form.platform !== 'linux') loadProjects()
  editorVisible.value = true
}

function showConnection(node, secret = '') {
  connectionId.value = node.id
  credential.value = secret
}

function clearConnection() {
  connectionId.value = null
  credential.value = ''
}

function acceptNode({ credential: secret, ...node }) {
  revision += 1
  const index = nodes.value.findIndex(item => item.id === node.id)
  if (index === -1) nodes.value.unshift(node)
  else nodes.value[index] = node
  if (secret) showConnection(node, secret)
}

async function saveNode() {
  if (saving.value || !formRef.value) return
  saving.value = true
  try {
    if (!await formRef.value.validate().catch(() => false)) return
    const { windows_path, windows_project, windows_args, windows_wait, windows_close_after, ...payload } = form
    const autoStart = form.platform === 'windows' && windows_path
    payload.script_enabled = Boolean(autoStart && form.script_enabled)
    payload.windows_project = autoStart ? windows_project : null
    payload.windows_launch = autoStart ? {
      path: windows_path, arguments: windows_args.split(/\r?\n/).map(arg => arg.trim()).filter(Boolean),
      wait_seconds: windows_wait, close_after: windows_close_after,
    } : null
    if (form.platform === 'android' && !payload.android_serial) payload.android_serial = null
    if (form.platform !== 'android') Object.assign(payload, { android_project: null, android_package: '', android_serial: null })
    const response = editingId.value
      ? await updateExecutionNode(editingId.value, payload)
      : await createExecutionNode(payload)
    editorVisible.value = false
    acceptNode(response)
    ElMessage.success(autoStart ? '已保存。更换程序路径或启动参数后，请重新下载执行器。' : '已保存执行节点')
  } catch (error) {
    ElMessage.error(errorText(error, '保存执行节点失败'))
  } finally {
    saving.value = false
  }
}

async function rotateCredential(node) {
  try {
    await ElMessageBox.confirm(`更换“${node.name}”的凭证会立即撤销原凭证、已复制的命令和当前连接，正在执行的任务可能中断。确定更换吗？`, '更换节点凭证', {
      confirmButtonText: '更换凭证', cancelButtonText: '取消', type: 'warning',
    })
  } catch {
    return
  }
  rotating.value = true
  try {
    acceptNode(await rotateExecutionNodeCredential(node.id))
  } catch (error) {
    ElMessage.error(errorText(error, '更换凭证失败'))
  } finally {
    rotating.value = false
  }
}

onMounted(() => {
  loadNodes()
})
useVisiblePoll(15000, () => loadNodes(true))
</script>

<style scoped>
.node-toolbar,
.node-filters,
.node-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.node-toolbar h1 {
  margin: 0 8px 0 0;
  font-size: 18px;
  font-weight: 600;
}
.node-filters .el-input { width: 220px; max-width: 100%; }
.node-filters .el-select { width: 120px; }
.node-actions { margin-inline-start: auto; }
.node-actions :deep(.el-button + .el-button) { margin-inline-start: 0; }
.node-error { margin-bottom: 12px; }
.node-form { max-height: calc(95vh - 130px); overflow-y: auto; padding: 2px 8px 0 2px; }
.node-hint { margin: 5px 0 0; font-size: 12px; color: var(--el-text-color-secondary); line-height: 18px; }
.node-editor-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; }
.node-editor-fields .el-select, .node-editor-fields .el-input-number { width: 100%; }
.node-version { color: var(--el-text-color-regular); font-size: 13px; }
.node-version.reported { font-family: Consolas, monospace; color: #24558c; font-weight: 600; }
@media (max-width: 520px) {
  .node-editor-fields { grid-template-columns: 1fr; }
  .node-filters { width: 100%; }
  .node-actions { margin-inline-start: 0; }
}
</style>

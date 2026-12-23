<template>
  <main class="git-page">
    <el-card shadow="never">
      <template #header>
        <div class="page-header">
          <h3>Git 仓库管理</h3>
          <div class="project-filter">
            <span>所属项目</span>
            <el-select
              v-model="project"
              filterable
              placeholder="请选择项目"
              @change="changeProject"
              :disabled="busy || show"
            >
              <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
            </el-select>
          </div>
          <div class="toolbar">
            <el-button type="danger" plain :icon="Delete" :disabled="locked || !selection.length"
              @click="removeRows(selection)">批量删除{{ selection.length ? '（' + selection.length + '）' : '' }}</el-button>
            <el-button v-if="data.removed?.length" :disabled="locked" @click="restoreOpen = true">恢复本地仓库</el-button>
            <el-button @click="load()" :loading="loading">刷新</el-button>
            <el-button @click="historyOpen = true">同步记录</el-button>
            <el-button type="primary" :disabled="locked" @click="edit()">新增仓库</el-button>
          </div>
        </div>
      </template>
      <el-alert
        v-if="job"
        type="info"
        :closable="false"
        show-icon
        :title="
          job.name + (job.status === 'queued' ? ' 正在排队，若长时间等待请检查 Git Sync 服务' : ' 正在同步，请稍候')
        "
      />
      <el-alert
        v-else-if="data.history[0]?.status === 'failed'"
        type="error"
        :closable="false"
        show-icon
        :title="data.history[0].name + ' · ' + data.history[0].message"
      />
      <el-table
        ref="table"
        v-loading="loading"
        @selection-change="selection = $event"
        :data="data.rows"
        row-key="alias"
        border
        stripe
        style="width: 100%"
        empty-text="该项目还没有仓库，请点击「新增仓库」"
      >
        <el-table-column type="selection" width="48" :selectable="canSelect" reserve-selection />
        <el-table-column label="项目名称" min-width="150" show-overflow-tooltip>
          <template #default>{{ projects.find((p) => p.id === project)?.name || '—' }}</template>
        </el-table-column>
        <el-table-column label="仓库名称" prop="name" min-width="150" show-overflow-tooltip />
        <el-table-column label="仓库地址" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ row.url || row.alias }}</template>
        </el-table-column>
        <el-table-column label="分支" min-width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ row.branch || '—' }}</template>
        </el-table-column>
        <el-table-column label="本地提交" width="116" align="center">
          <template #default="{ row }">{{ row.commit?.slice(0, 8) || '—' }}</template>
        </el-table-column>
        <el-table-column label="同步方式" width="120" align="center">
          <template #default="{ row }">{{
            !row.managed ? '本地工作区' : row.auto ? '每 10 分钟' : '手动拉取'
          }}</template>
        </el-table-column>
        <el-table-column label="最近同步" width="110" align="center">
          <template #default="{ row }">
            <el-tag
              v-if="last(row)"
              :type="tone[last(row).status]"
              size="small"
              :title="date(last(row).created) + ' ' + last(row).message"
              >{{ states[last(row).status] }}</el-tag
            >
            <span v-else>{{ row.available ? '已登记' : '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }"
            ><el-tag :type="row.active ? 'success' : 'info'" size="small">{{
              row.active ? '启用' : '未启用'
            }}</el-tag></template
          >
        </el-table-column>
        <el-table-column label="操作" width="190" align="left" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.managed"
              link
              type="primary"
              :icon="Edit"
              title="编辑"
              aria-label="编辑"
              :disabled="locked"
              @click="edit(row)"
            />
            <el-button
              v-if="!row.managed && /^https?:/.test(row.url)"
              link
              type="primary"
              :icon="Link"
              title="登记远程"
              aria-label="登记远程"
              :disabled="locked"
              @click="edit({ name: row.name, url: row.url, branch: row.branch, auto: false, username: '' })"
            />
            <el-button
              v-if="row.managed && projects.length > 1"
              link type="primary" :icon="Link"
              title="关联其他项目" aria-label="关联其他项目"
              :disabled="locked" @click="associate(row)"
            />
            <el-button
              v-if="row.managed || row.active"
              link
              type="primary"
              :icon="Refresh"
              :title="row.managed ? '拉取' : '同步发布'"
              :aria-label="row.managed ? '拉取' : '同步发布'"
              :disabled="locked"
              @click="act(row, row.managed ? 'pull' : 'activate')"
            />
            <el-button
              v-if="!row.active"
              link
              type="success"
              :icon="CircleCheck"
              title="启用"
              aria-label="启用"
              :disabled="locked"
              @click="act(row, 'activate')"
            />
            <el-button
              link
              type="danger"
              :icon="Delete"
              title="删除"
              aria-label="删除"
              :disabled="locked"
              @click="removeRows([row])"
            />
          </template>
        </el-table-column>
      </el-table>
      <p v-if="project" class="hint">
        已发布版本 {{ data.published?.slice(0, 10) || '暂无' }} ·
        启用同步的节点空闲时自动下载脚本和依赖。每个项目启用一个仓库，新版本需复核用例关联。
        <el-button link type="primary" @click="$router.push({ name: 'ScriptAssets', query: { project } })"
          >查看自动化资产 →</el-button
        >
      </p>
    </el-card>
    <el-dialog v-model="restoreOpen" title="恢复本地仓库" width="min(480px, 95vw)">
      <p class="hint">恢复后仅重新显示在列表中，不会自动启用。</p>
      <div v-for="row in data.removed" :key="row.alias" class="restore-row">
        <span>{{ row.name }} · {{ row.alias }}</span>
        <el-button link type="primary" :disabled="locked" @click="send('restore', row)">恢复</el-button>
      </div>
    </el-dialog>
    <el-dialog
      v-model="show"
      :title="form.id ? '编辑 Git 仓库' : form.fromProject ? '关联其他项目' : '新增 Git 仓库'"
      width="min(560px,94vw)"
      :close-on-click-modal="false"
      :show-close="!busy"
      :close-on-press-escape="!busy"
      @closed="form = {}"
    >
      <el-form label-position="top" :disabled="busy" @submit.prevent>
        <el-form-item label="所属项目" required>
          <el-select v-model="form.project" filterable placeholder="请选择关联项目" :disabled="!!form.id">
            <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id"
              :disabled="p.id === form.fromProject" />
          </el-select>
          <div v-if="form.fromProject" class="url">保留原项目的配置。目标项目独立同步，需要认证时请重新填写凭据。</div>
          <div v-else-if="form.id" class="url">如需用于其他项目，请在列表中点击「关联其他项目」。</div>
        </el-form-item>
        <el-form-item label="仓库地址" required
          ><el-input
            v-model.trim="form.url"
            :readonly="!!form.fromProject"
            placeholder="https://git.example.com/team/automation.git"
            @blur="suggest"
        /></el-form-item>
        <div class="pair">
          <el-form-item label="仓库名称" required
            ><el-input v-model.trim="form.name" maxlength="90"
          /></el-form-item>
          <el-form-item label="分支" required
            ><el-input v-model.trim="form.branch" placeholder="main"
          /></el-form-item>
        </div>
        <el-form-item label="认证方式"
          ><el-radio-group v-model="auth"
            ><el-radio value="none">匿名访问</el-radio
            ><el-radio value="token">用户名和 Token</el-radio></el-radio-group
          ></el-form-item
        >
        <div v-if="auth === 'token'" class="pair">
          <el-form-item label="用户名"><el-input v-model.trim="form.username" autocomplete="off" /></el-form-item>
          <el-form-item label="访问 Token"
            ><el-input
              v-model="form.token"
              type="password"
              autocomplete="new-password"
              :placeholder="form.has_token ? '留空保留原 Token' : '只需读取权限'"
          /></el-form-item>
        </div>
        <el-alert
          v-if="auth === 'token' && /^http:/i.test(form.url)"
          type="warning"
          :closable="false"
          title="HTTP 会明文传输凭据，建议使用 HTTPS。"
        />
        <el-form-item><el-switch v-model="form.auto" />　每 10 分钟自动拉取</el-form-item>
        <el-alert
          :closable="false"
          title="仅添加可信仓库。所选项目没有启用的仓库时，保存后将自动启用并发布脚本。"
        />
        <p v-if="tested" class="success">连接成功 · {{ tested.slice(0, 12) }}</p>
        <p v-if="failure" class="failure">{{ failure }}</p>
      </el-form>
      <template #footer>
        <el-button style="float: left" @click="submit('probe')" :disabled="busy">测试连接</el-button>
        <el-button @click="show = false" :disabled="busy">取消</el-button>
        <el-button type="primary" :loading="busy" @click="submit('save')">保存并拉取</el-button>
      </template>
    </el-dialog>
    <el-drawer v-model="historyOpen" title="同步记录 · 最近 50 次" size="min(600px,95vw)">
      <el-empty v-if="!data.history.length" description="暂无同步记录" />
      <article v-for="h in data.history" :key="h.id">
        <el-tag :type="tone[h.status]">{{ states[h.status] }}</el-tag> <b>{{ h.name }}</b> · {{ actions[h.action] }}
        <div class="url">
          {{ date(h.created) }}　<code>{{ h.revision?.slice(0, 12) }}</code>
        </div>
        <div>{{ h.message }}</div>
      </article>
    </el-drawer>
  </main>
</template>
<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Edit, Link, CircleCheck, Delete } from '@element-plus/icons-vue'
import api from '@/api'
import { getProjects } from '@/api/projects'
const route = useRoute()
const url = 'automation/git-repositories/'
const projects = ref([]),
  project = ref(),
  data = ref({ rows: [], history: [] })
const show = ref(false),
  historyOpen = ref(false),
  form = ref({}),
  auth = ref('none'),
  tested = ref(''),
  failure = ref('')
const busy = ref(false),
  loading = ref(false)

const table = ref()
const selection = ref([])
const restoreOpen = ref(false)
const canSelect = () => !locked.value
const job = computed(() => data.value.history.find((h) => ['queued', 'running'].includes(h.status)))
const locked = computed(() => !project.value || busy.value || loading.value || !!job.value)
const last = (row) => data.value.history.find((h) => h.alias === row.alias)
const states = { queued: '排队中', running: '同步中', success: '成功', failed: '失败' }
const tone = { queued: 'info', running: 'primary', success: 'success', failed: 'danger' }
const actions = { activate: '启用并发布', auto: '自动拉取', save: '保存并拉取', pull: '手动拉取' }
const date = (t) => new Date(t).toLocaleString('zh-CN', { hour12: false })
let timer,
  sequence = 0,
  disposed = false
function reason(e) {
  const d = e.response?.data
  return d?.detail || (typeof d === 'object' && Object.values(d).flat()[0]) || '请求失败，请检查网络及后端服务'
}
async function load(silent = false) {
  const id = ++sequence
  clearTimeout(timer)
  if (!project.value) return
  loading.value = !silent
  try {
    const result = await api.get(url, { params: { project: project.value }, timeout: 30000 })
    if (id !== sequence) return
    const previous = job.value
    if (selection.value.some(old => !result.rows.some(row =>
      row.alias === old.alias && row.updated === old.updated && row.active === old.active
    ))) table.value?.clearSelection()
    data.value = result
    if (previous && !job.value) {
      const done = result.history.find((h) => h.id === previous.id)
      if (done?.status === 'success') ElMessage.success(done.message)
    }
  } catch (e) {
    if (!silent) ElMessage.error(reason(e))
  } finally {
    if (id === sequence && !disposed) {
      loading.value = false
      timer = setTimeout(() => load(true), job.value ? 3000 : 45000)
    }
  }
}
function changeProject() {
  table.value?.clearSelection()
  data.value = { rows: [], history: [] }
  load()
}
function edit(row) {
  form.value = row
    ? { ...row, token: '' }
    : { name: '', url: '', branch: 'main', username: '', token: '', auto: false }
  form.value.project = project.value
  auth.value = row?.has_token ? 'token' : 'none'
  show.value = true
}
function associate(row) {
  edit({ name: row.name, url: row.url, branch: row.branch, auto: false, username: '' })
  form.value.fromProject = project.value
  form.value.project = undefined
  auth.value = row.has_token ? 'token' : 'none'
}
watch(
  [form, auth],
  () => {
    tested.value = failure.value = ''
  },
  { deep: true },
)
function suggest() {
  if (!form.value.name)
    form.value.name = form.value.url
      .split('/')
      .pop()
      .replace(/\.git$/i, '')
}
async function send(action, values, target = project.value) {
  busy.value = true
  try {
    const result = await api.post(url, { ...values, action, project: target }, { timeout: 35000 })
    if (action === 'probe') {
      tested.value = result.commit
      return
    }
    show.value = false
    if (project.value !== target) {
      project.value = target
      data.value = { rows: [], history: [] }
    }
    table.value?.clearSelection()
    if (result.removed) ElMessage.success(`已删除 ${result.deleted} 个仓库配置`)
    else if (result.restored) {
      restoreOpen.value = false
      ElMessage.success('已恢复本地仓库')
    } else ElMessage.success('已加入同步队列')
    await load()
  } catch (e) {
    if (show.value) failure.value = reason(e)
    else ElMessage.error(reason(e))
  } finally {
    busy.value = false
  }
}
function submit(action) {
  suggest()
  const f = form.value
  tested.value = failure.value = ''
  if (!f.project || f.project === f.fromProject) {
    failure.value = '请选择关联项目'
    return
  }
  if (!f.name || !f.branch || !f.url || (auth.value === 'token' && !f.username)) {
    failure.value = '请填写完整的仓库信息'
    return
  }
  const { id, updated, name, url, branch, auto } = f
  const credentials = auth.value === 'token' ? { username: f.username, token: f.token } : {}
  return send(action, { id, updated, name, url, branch, auto, ...credentials }, f.project)
}
async function removeRows(rows) {
  if (locked.value || !rows.length) return
  const projectId = project.value
  const items = rows.map(({ id, alias, updated }) => ({ id, alias, updated }))
  const active = rows.find(row => row.active)
  const names = rows.slice(0, 3).map(row => '「' + row.name + '」').join('、')
  const message = [
    `确认删除${names}${rows.length > 3 ? '等' : ''}共 ${items.length} 个仓库配置？`,
    active && `当前启用的「${active.name}」将停止同步，不会自动切换仓库。`,
    rows.some(row => row.managed) && '已保存的对应凭据将被删除。',
    rows.some(row => !row.managed) && '本地仓库仅移出列表，之后可恢复。',
    '远端仓库、磁盘文件、已发布脚本和历史报告均保留。'
  ].filter(Boolean).join(' ')
  const confirmed = await ElMessageBox.confirm(message, items.length > 1 ? '批量删除仓库' : '删除仓库', {
    type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger'
  }).catch(() => false)
  if (!confirmed || locked.value || project.value !== projectId) return
  const payload = items.length === 1 ? items[0] : { items }
  await send(items.length === 1 ? 'delete' : 'batch_delete', { ...payload, confirm_active: active?.alias })
}
async function act(row, action) {
  if (action === 'activate' || row.active) {
    const question = '确认使用该可信仓库？平台将加载脚本配置并发布，新版本需要复核关联。'
    if (!(await ElMessageBox.confirm(question, row.name, { type: 'warning' }).catch(() => false))) return
  }
  send(action, { id: row.id, alias: row.alias, updated: row.updated })
}
onMounted(async () => {
  try {
    for (let page = 1; ; page++) {
      const list = await getProjects({ page, page_size: 100 })
      projects.value.push(...list.results)
      if (!list.next) break
    }
    project.value =
      projects.value.find((p) => p.id === Number(route.query.project))?.id ||
      projects.value.find((p) => p.versions?.some((v) => v.category === 'dev_library'))?.id ||
      projects.value[0]?.id
    await load()
  } catch (e) {
    ElMessage.error(reason(e))
  }
})
onUnmounted(() => {
  disposed = true
  clearTimeout(timer)
})
</script>
<style scoped>
.git-page {
  padding-bottom: 20px;
}
.page-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px 20px;
}
.page-header h3 {
  margin: 0;
  font-size: 18px;
}
.project-filter {
  display: flex;
  align-items: center;
  gap: 14px;
  max-width: 100%;
}
.project-filter span {
  white-space: nowrap;
}
.project-filter :deep(.el-select) {
  width: 280px;
  min-width: 0;
}
.restore-row { display: flex; justify-content: space-between; align-items: center; padding: 8px 0; overflow-wrap: anywhere; }
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-inline-start: auto;
}
.toolbar .el-button + .el-button {
  margin-left: 0;
}
.url,
.hint {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.hint {
  line-height: 1.7;
  margin-top: 20px;
}
.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}
article {
  line-height: 1.85;
  padding: 12px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.success {
  color: var(--el-color-success);
}
.failure {
  color: var(--el-color-danger);
}
.el-alert {
  margin-bottom: 12px;
}
</style>

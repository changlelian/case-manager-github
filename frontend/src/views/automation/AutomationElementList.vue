<template>
  <el-card shadow="never" class="elements">
    <template #header>
      <div class="toolbar">
        <h1>元素库</h1>
        <el-select v-model="filters.project" clearable filterable placeholder="全部项目" aria-label="筛选项目"
          @change="filters.version = null; selectScreen(null)">
          <el-option v-for="item in projects" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
        <el-select v-model="filters.version" clearable filterable placeholder="全部用例版本" aria-label="筛选用例版本"
          :disabled="!filters.project" @change="selectScreen(null)">
          <el-option v-for="item in versions" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
        <el-select v-model="filters.enabled" clearable placeholder="全部状态" aria-label="筛选启用状态" @change="load(1)">
          <el-option label="已启用" :value="true" />
          <el-option label="已停用" :value="false" />
        </el-select>
        <el-input v-model="search" clearable placeholder="元素名称、模块或节点" aria-label="搜索元素"
          @keyup.enter="query" @clear="query" />
        <el-button type="primary" :icon="Search" @click="query">查询</el-button>
        <el-button :icon="Refresh" class="refresh" @click="load(page, true)">刷新</el-button>
      </div>
    </template>
    <el-alert v-if="error" type="error" show-icon :closable="false" :title="error" />
    <div class="library">
      <aside class="navigation" aria-label="页面结构">
        <div class="section-title">页面结构</div>
        <button class="tree-choice" :class="{ chosen: screen === 'mapped' }" @click="selectScreen('mapped')">
          全部页面 <span>{{ pages.length }}</span>
        </button>
        <el-tree v-if="pages.length" ref="treeRef" :data="tree" node-key="id" :indent="14"
          default-expand-all highlight-current :expand-on-click-node="false" :current-node-key="screen"
          @node-click="openPage">
          <template #default="{ data }">
            <div class="tree-node" :class="{ group: data.group }" :title="data.detail || data.label">
              <div class="tree-name">
                <span v-if="!data.group" class="dot" :class="data.status" :title="states[data.status]" />
                <span class="truncate">{{ data.label }}</span>
                <span v-if="!data.group" class="count">{{ data.count }}</span>
              </div>
              <div v-if="data.group" class="truncate secondary">{{ data.detail }}</div>
            </div>
          </template>
        </el-tree>
        <p class="secondary" v-else>使用 1.19 或更高版本的 Windows 执行器。首次识别页面后，这里会显示层级。</p>
        <button v-if="legacyCount" class="tree-choice legacy" :class="{ chosen: screen === 'legacy' }"
          @click="selectScreen('legacy')">历史动作记录 <span>{{ legacyCount }}</span></button>
      </aside>
      <section class="control-list">
        <div class="screen-head">
          <div class="section-title">{{ heading }}</div>
          <el-tag v-if="current" size="small" :type="stateType[current.status]">{{ states[current.status] }}</el-tag>
          <span class="secondary">{{ total }} 条</span>
        </div>
        <div class="intro secondary" v-if="current?.entrances.length">入口 · {{ entranceText }}</div>
        <div class="intro secondary" v-else-if="screen === 'legacy'">保留早期执行器和未归类的动作记录，历史数据不作为页面验证依据。</div>
        <div class="intro secondary" v-else>同一页面的控件合并展示。只有页面和控件均已验证，才允许复用。</div>
    <el-table v-loading="loading" :data="rows" row-key="id" border stripe>
      <template #empty>
        <div v-if="!loading && !error" class="empty">
          <strong>{{ filtered ? '未找到匹配的元素' : '暂无已学习的元素' }}</strong>
          <span v-if="!filtered">运行正式用例或模块探索后，刷新查看发现的控件。</span>
        </div>
      </template>
      <el-table-column label="元素名称" min-width="164">
        <template #default="{ row }">
          <div class="truncate" :title="row.name">{{ row.name }}</div>
          <div v-if="row.learned_case_id" class="secondary">
            用例 #{{ row.learned_case_id }} · {{ row.learned_step ? '第 ' + row.learned_step + ' 步' : '整例通过' }}
            <span v-if="row.action_number"> · 动作 {{ row.action_number }}</span>
          </div>
          <div v-else class="secondary">{{ row.page ? '页面扫描' : '历史记录' }}</div>
        </template>
      </el-table-column>
      <el-table-column v-if="screen !== 'legacy'" label="类型与操作" min-width="115">
        <template #default="{ row }">
          <span>{{ controlLabels[row.control_type] || '其他控件' }}</span>
          <div class="secondary">{{ row.action_names?.join('、') || '尚未操作' }}</div>
        </template>
      </el-table-column>
      <el-table-column v-else label="操作类型" width="90">
        <template #default="{ row }"><el-tag size="small" :type="row.kind === 'tap' ? 'primary' : 'info'">
          {{ row.kind_name || (row.kind === 'tap' ? '点击' : '输入') }}</el-tag></template>
      </el-table-column>
      <el-table-column v-if="screen !== 'legacy'" label="学习状态" width="108">
        <template #default="{ row }">
          <el-tag size="small" :type="stateType[row.status]">{{ states[row.status] }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="screen === 'mapped'" label="所属页面" prop="page_name" min-width="130" show-overflow-tooltip />
      <el-table-column v-if="!current" label="项目 / 用例版本" min-width="168">
        <template #default="{ row }">
          <div class="truncate" :title="row.project_name">{{ row.project_name }}</div>
          <div class="secondary truncate" :title="row.version_name">{{ row.version_name }}</div>
        </template>
      </el-table-column>
      <el-table-column v-if="!current" label="所属模块" prop="module" min-width="116" show-overflow-tooltip />
      <el-table-column v-if="!current" label="执行节点" min-width="125">
        <template #default="{ row }">
          <div class="truncate" :title="row.node_name">{{ row.node_name }}</div>
          <div class="secondary">{{ row.platform === 'android' ? 'Android' : 'Windows' }}</div>
        </template>
      </el-table-column>
      <el-table-column label="定位方式" min-width="148">
        <template #default="{ row }">
          <span v-if="row.page || row.ready || row.observe_only">{{ methods[row.method] || '局部图像匹配' }}</span>
          <span v-else class="pending">待重新学习</span>
          <div v-if="!row.ready && (row.page || row.observe_only)" class="secondary">仅记录，不自动执行</div>
        </template>
      </el-table-column>
      <el-table-column min-width="134">
        <template #header>
          <el-tooltip content="成功率按复用成功次数除以复用次数计算。AI 回退表示定位未命中后由模型重新识别。">
            <span>复用统计 <el-icon><QuestionFilled /></el-icon></span>
          </el-tooltip>
        </template>
        <template #default="{ row }">
          <div>{{ row.reuses }} 次<span v-if="row.reuses"> · {{ Math.round(1000 * row.successes / row.reuses) / 10 }}%</span></div>
          <div class="secondary">AI 回退 {{ row.misses }} 次</div>
        </template>
      </el-table-column>
      <el-table-column label="更新时间" min-width="118">
        <template #default="{ row }">
          <div>{{ new Date(row.updated_at).toLocaleDateString('zh-CN') }}</div>
          <div class="secondary">{{ new Date(row.updated_at).toLocaleTimeString('zh-CN', { hour12: false }) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="启用" width="78" fixed="right" align="center">
        <template #default="{ row }">
          <el-switch :model-value="row.enabled" :loading="busy === row.id" :disabled="busy != null"
            :aria-label="'启用 ' + row.name" @change="toggle(row, $event)" />
        </template>
      </el-table-column>
      <el-table-column label="操作" width="75" fixed="right" align="center">
        <template #default="{ row }">
          <el-button type="danger" :icon="Delete" link title="删除元素" :aria-label="'删除 ' + row.name"
            :disabled="busy != null" @click="remove(row)" />
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="total > 20" :total="total" :page-size="20" :current-page="page"
      layout="prev, pager, next" @update:current-page="load" />
      </section>
    </div>
  </el-card>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { Delete, QuestionFilled, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getProjects } from '@/api/projects'
import { getElements, getElementPages, toggleElement, deleteElement } from '@/api/automationElements'
import { executionVersions } from './planUi'
import { pagePath, pageTree, states, stateType, controlLabels } from './pageTree'

const projects = ref([])
const methods = { uia: '控件属性', uia_image: '控件属性优先，图像备用', image: '局部图像匹配', none: '动作记录' }
const rows = ref([])
const pages = ref([])
const screen = ref(null)
const legacyCount = ref(0)
const treeRef = ref()
const tree = computed(() => pageTree(pages.value))
const current = computed(() => pages.value.find(p => p.id === screen.value))
const heading = computed(() => current.value ? pagePath(pages.value, current.value)
  : screen.value === 'legacy' ? '历史动作记录' : '全部页面的控件')
const entranceText = computed(() => current.value?.entrances.map(e => {
  const parent = pages.value.find(p => p.id === e.parent)
  return (parent ? parent.name + ' → ' : '') + e.via
}).join('、'))
function selectScreen(value) {
  screen.value = value
  treeRef.value?.setCurrentKey(typeof value === 'number' ? value : null)
  load(1)
}
function openPage(node) {
  if (!node.group) selectScreen(node.id)
  else treeRef.value?.setCurrentKey(current.value?.id ?? null)
}
const page = ref(1)
const total = ref(0)
const search = ref('')
const filters = reactive({ project: null, version: null, enabled: null, search: '' })
const versions = computed(() => executionVersions(projects.value, filters.project))
const filtered = computed(() => filters.project || filters.search || typeof filters.enabled === 'boolean')
const error = ref('')
const busy = ref(null)
const loading = ref(false)
let request = 0
let timer
let refreshing = false

function query() {
  filters.search = search.value.trim()
  load(1)
}

async function load(number, refreshProjects = false, silent = false) {
  const id = ++request
  if (!silent) loading.value = true
  try {
    if (refreshProjects) {
      const all = []
      for (let n = 1; ; n++) {
        const data = await getProjects({ page: n, page_size: 100 })
        if (request !== id) return
        all.push(...data.results)
        if (!data.next) break
      }
      projects.value = all
    }
    const library = await getElementPages({ project: filters.project, version: filters.version })
    if (request !== id) return
    if (JSON.stringify(pages.value) !== JSON.stringify(library.pages)) pages.value = library.pages
    legacyCount.value = library.legacy
    if (!screen.value || (typeof screen.value === 'number' && !current.value) ||
        (screen.value === 'legacy' && !legacyCount.value)) {
      screen.value = pages.value.length || !legacyCount.value ? 'mapped' : 'legacy'
      number = 1
    }
    const data = await getElements({ ...filters, screen: screen.value, page: number, page_size: 20 })
    if (request !== id) return
    error.value = ''
    rows.value = data.results
    total.value = data.count
    page.value = number
  } catch (e) {
    if (request !== id) return
    if (e.response?.status === 404 && number > 1) return load(1)
    error.value = '元素库加载失败，请刷新重试'
  } finally {
    if (request === id) loading.value = false
  }
}

async function toggle(row, enabled) {
  busy.value = row.id
  try {
    await toggleElement(row.id, enabled)
    ElMessage.success((enabled ? '已启用' : '已停用') + '，下一条用例生效')
    await load(page.value)
  } catch { ElMessage.error('修改元素状态失败') }
  finally { busy.value = null }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm('删除「' + row.name + '」的定位和统计记录？下次对应步骤验证通过后可重新学习。', '删除元素',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    busy.value = row.id
    await deleteElement(row.id)
    ElMessage.success('已删除元素')
    await load(rows.value.length === 1 && page.value > 1 ? page.value - 1 : page.value)
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error('删除元素失败')
  } finally { busy.value = null }
}

onMounted(() => {
  load(1, true)
  timer = setInterval(async () => {
    if (document.hidden || busy.value != null || loading.value || refreshing) return
    refreshing = true
    try { await load(page.value, false, true) }
    finally { refreshing = false }
  }, 5000)
})
onUnmounted(() => {
  clearInterval(timer)
  request++
})
</script>

<style scoped>
.elements :deep(.el-card__header) { padding: 14px 18px; }
.library { display: grid; grid-template-columns: clamp(200px, 19%, 250px) minmax(0,1fr); gap: 18px; }
.control-list :deep(.el-table) { font-size: 14px; }
.control-list :deep(.el-table th.el-table__cell) { background: var(--el-fill-color-light); }
.control-list :deep(.el-table .cell) { padding-inline: 10px; }
.navigation { border-right: 1px solid var(--el-border-color-lighter); padding-right: 16px; min-width: 0; }
.section-title { font-size: 15px; font-weight: 600; line-height: 24px; }
.screen-head, .tree-name, .tree-choice { display: flex; align-items: center; gap: 8px; }
.screen-head { flex-wrap: wrap; }
.intro { margin: 6px 0 14px; line-height: 1.6; }
.control-list { min-width: 0; }
.tree-choice { width: 100%; justify-content: space-between; margin: 12px 0 6px; cursor: pointer; border: 0; border-radius: 5px; padding: 9px; font: inherit; font-size: 14px; background: transparent; color: var(--el-text-color-regular); }
.tree-choice:hover, .chosen { color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.legacy { margin-top: 18px; }
.navigation :deep(.el-tree-node__content) { height: auto; border-radius: 5px; }
.navigation :deep(.el-tree) { max-height: 62vh; overflow: auto; }
.tree-node { flex: 1; min-width: 0; padding: 8px 6px 8px 0; font-size: 13px; }
.group .tree-name { font-weight: 600; margin-bottom: 4px; }
.count { margin-left: auto; color: var(--el-text-color-secondary); font-size: 12px; }
.dot { width: 7px; height: 7px; border-radius: 50%; background: var(--el-color-info); flex-shrink: 0; }
.dot.verified { background: var(--el-color-success); }
.dot.pending { background: var(--el-color-warning); }
.dot.conflict, .dot.invalid { background: var(--el-color-danger); }
@media (max-width: 900px) {
  .library { grid-template-columns: minmax(0,1fr); }
  .navigation { border-right: none; padding: 0; }
  .navigation :deep(.el-tree) { max-height: 230px; }
}
.toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 12px; }
h1 { font-size: 18px; margin: 0 6px 0 0; }
.toolbar .el-select { width: 158px; }
.toolbar .el-input { width: 220px; }
.toolbar .refresh { margin-left: auto; }
.truncate { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.secondary { font-size: 12px; color: var(--el-text-color-secondary); }
.pending { color: var(--el-color-warning-dark-2); }
.el-pagination { margin-top: 14px; justify-content: flex-end; }
.empty { display: grid; gap: 8px; line-height: 1.6; padding: 42px 16px; }
.empty strong { color: var(--el-text-color-regular); }
.empty span { font-size: 13px; }
</style>

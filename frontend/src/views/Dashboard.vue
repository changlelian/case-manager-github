<template>
  <section class="dashboard">
    <header class="dashboard-hero">
      <div class="hero-grid" aria-hidden="true"></div>
      <div class="hero-content">
        <div class="hero-kicker"><span></span> WORKSPACE OVERVIEW</div>
        <h2>测试资产<span>运行总览</span></h2>
        <p>汇集基线、执行与项目协同数据，让每一次测试都清晰可追溯。</p>
      </div>
      <div class="hero-actions">
        <span class="hero-date">{{ currentDate }}</span>
        <el-button plain :icon="Refresh" :loading="loading" class="hero-refresh" @click="fetchData">刷新数据</el-button>
      </div>
      <div class="metric-grid">
        <div class="metric-card metric-created">
          <span class="overview-label">今日新增</span>
          <div class="overview-value">
            <strong>{{ userStats.created || 0 }}</strong>
            <em>个用例</em>
          </div>
        </div>
        <div class="metric-card metric-updated">
          <span class="overview-label">今日更新</span>
          <div class="overview-value">
            <strong>{{ userStats.edited || 0 }}</strong>
            <em>个用例</em>
          </div>
        </div>
        <div class="metric-card metric-executed">
          <span class="overview-label">今日执行</span>
          <div class="overview-value">
            <strong>{{ userStats.executed || 0 }}</strong>
            <em>个用例</em>
          </div>
        </div>
      </div>
    </header>

    <el-row :gutter="20" class="section-row">
      <el-col :xs="24" :md="15">
        <el-card shadow="never" class="dashboard-card panel-card">
          <div class="panel-heading chart-heading">
            <div>
              <h3>当前版本用例分布</h3>
              <span>按项目查看版本用例数量</span>
            </div>
            <div class="chart-filter">
              <el-select v-model="selectedProjectId" size="small" @change="fetchChart">
                <el-option
                  v-for="option in projectOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </div>
          </div>
          <div v-loading="chartLoading" ref="chartRef" class="version-chart"></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :md="9">
        <el-card shadow="never" class="dashboard-card panel-card">
          <div class="panel-heading">
            <div>
              <h3>参与的项目</h3>
              <span>当前可参与的项目列表</span>
            </div>
            <b>{{ projects.length }}</b>
          </div>
          <el-table
            v-loading="loading"
            :data="projects"
            style="width: 100%"
            height="300"
            empty-text="暂无可参与的项目"
          >
            <el-table-column prop="name" label="项目名称" min-width="160" show-overflow-tooltip />
            <el-table-column label="角色" width="88" align="center">
              <template #default="{ row }">
                <el-tag size="small" effect="plain" class="project-tag">
                  {{ getProjectRoleLabel(row.role) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="88" align="center">
              <template #default="{ row }">
                <el-tag size="small" effect="plain" class="project-tag" :class="{ 'is-active': row.status === 'active' }">
                  {{ getProjectStatusLabel(row.status) }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="dashboard-card panel-card recent-logs-card">
      <div class="panel-heading log-heading">
        <div>
          <h3>最近操作</h3>
          <span>用例相关的最新变更记录</span>
        </div>
        <el-radio-group v-model="logFilter" size="small" @change="fetchLogs">
          <el-radio-button value="day">今日</el-radio-button>
          <el-radio-button value="month">本月</el-radio-button>
          <el-radio-button value="year">本年</el-radio-button>
        </el-radio-group>
      </div>
      <el-table
        v-loading="logsLoading"
        :data="logs"
        style="width: 100%"
        max-height="340"
        empty-text="当前时间范围内暂无操作记录"
      >
        <el-table-column label="时间" width="180" align="center">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="operator" label="操作人" width="110" show-overflow-tooltip />
        <el-table-column label="操作" width="110" align="center">
          <template #default="{ row }">
            <el-tag
              size="small"
              effect="plain"
              class="log-action"
              :class="{ 'is-danger': getLogType(row.action) === 'danger' }"
            >
              {{ getLogActionLabel(row.action) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="用例" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <el-button v-if="row.test_case_id" link type="primary" @click="openTestCase(row)">
              #{{ row.test_case_id }} {{ row.test_case }}
            </el-button>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="内容" min-width="260" show-overflow-tooltip>
          <template #default="{ row }">{{ getLogContent(row.content) }}</template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="release-notes-card panel-card">
      <div class="panel-heading release-notes-heading">
        <div>
          <h3>更新说明</h3>
          <span>平台功能更新与体验优化记录</span>
        </div>
        <el-tag size="small" effect="plain" class="release-visibility">全员可见</el-tag>
      </div>
      <div class="release-notes-list">
        <article v-for="note in latestReleaseNotes" :key="`${note.date}-${note.version}-${note.title}`" class="release-note">
          <time class="release-date">{{ note.date }}</time>
          <div class="release-note-main">
            <div class="release-note-title">
              <strong>{{ note.title }}</strong>
              <el-tag size="small" effect="plain">{{ note.version }}</el-tag>
            </div>
            <ul>
              <li v-for="item in note.items" :key="item">{{ item }}</li>
            </ul>
          </div>
        </article>
        <el-collapse v-if="historicalReleaseNotes.length" v-model="activeReleaseHistory" class="release-history">
          <el-collapse-item name="history">
            <template #title>
              <div class="release-history-title">
                <strong>历史更新</strong>
                <span>{{ historicalReleaseNotes[0].date }} · {{ historicalReleaseNotes[0].version }}</span>
              </div>
            </template>
            <div class="release-history-list">
              <article v-for="note in historicalReleaseNotes" :key="`${note.date}-${note.version}-${note.title}`" class="release-note">
                <time class="release-date">{{ note.date }}</time>
                <div class="release-note-main">
                  <div class="release-note-title">
                    <strong>{{ note.title }}</strong>
                    <el-tag size="small" effect="plain">{{ note.version }}</el-tag>
                  </div>
                  <ul>
                    <li v-for="item in note.items" :key="item">{{ item }}</li>
                  </ul>
                </div>
              </article>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>
    </el-card>
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { Refresh } from '@element-plus/icons-vue'
import { getDashboardStats } from '@/api/testcases'
import { buildDashboardChartParams, toDashboardProjectOptions } from '@/composables/dashboardChartFilters'

const router = useRouter()
const projects = ref([])
const logs = ref([])
const userStats = ref({})
const chartRef = ref(null)
const selectedProjectId = ref('all')
const logFilter = ref('day')
const loading = ref(false)
const chartLoading = ref(false)
const logsLoading = ref(false)
let chartInstance = null

const releaseNotes = [
  {
    date: '2026-12-23',
    version: 'v4.3.0',
    title: '传统脚本与 AI 混合执行',
    items: [
      '任务可选 AI 执行、混合执行或仅脚本。混合模式优先运行已关联脚本，脚本失败后重启软件，就绪后由 AI 接手。',
      '管理员可按项目管理 Git 仓库。自动化资产只显示当前启用仓库的脚本，支持按用例标题查找、核对步骤和确认关联。',
      '测试经理和测试员可管理自己的节点，只能使用自己创建的节点启动任务。执行计划、任务和报告按创建账号隔离。',
    ],
  },
  {
    date: '2026-12-19',
    version: 'v4.2.1',
    title: '视觉模型代理端口调整',
    items: [
      '视觉模型代理改用本机端口 8156，避免与占用 8001 的服务冲突。',
      '升级后管理员需重启前端和模型代理。现有执行节点可继续使用原平台地址，无需重新下载执行器。',
    ],
  },
  {
    date: '2026-12-19',
    version: 'v4.2.0',
    title: '多节点并行执行与日志刷新优化',
    items: [
      '自动执行列表只刷新有变化的任务，执行日志只加载新增步骤。切回页面时自动同步最新进度。',
      '视觉模型请求由独立服务处理。管理员可在「系统设置 → AI 模型管理」调整总并发、单节点并发和排队上限。',
      '平台支持 PostgreSQL 和 Redis。新增截图与报告单独保存，历史记录仍可查看。',
    ],
  },
  {
    date: '2026-12-17',
    version: 'v4.1.0',
    title: '执行器下载与断线恢复',
    items: [
      '在「执行节点」下载 Windows 或 Linux 版执行器，首次启动自动接入对应节点。测试 Android 应用时可自动识别已授权的设备。',
      '短暂断线后自动重试通信。视觉模型请求恢复后继续当前步骤，不重复点击或提交。',
      '将鼠标悬停在「已中断」上可查看原因。执行日志会显示中断详情，任务日志会记录通信恢复情况。',
    ],
  },
  {
    date: '2026-12-17',
    version: 'v4.0.0',
    title: 'AI 自动化与测试报告',
    items: [
      '按模块选择用例，通过 AI 解析或按原文拆分生成执行计划，审核后可在多个执行节点并行运行。',
      '执行日志按模块和用例展示步骤、断言与截图。测试报告支持逐条回放 Midscene 操作。',
      '测试设备按项目管理，用例支持多选和批量更新设备。API 与 MCP 扩展了项目、版本和用例查询。',
    ],
  },
  {
    date: '2026-12-11',
    version: 'v3.2.2',
    title: '用例管理与通知体验优化',
    items: [
      '统一后台页面边距和筛选布局，基线库与执行库显示实际用例数。项目管理显示成员，用例类型可按项目新增和查看。',
      '成员备注保存后立即置顶，变更记录分列对照修改前后的内容。通知渠道支持自定义名称，备注的机器人通知在后台发送。',
      '二次开发菜单提供 API 文档和 MCP 文档，可按目录跳转和复制代码。',
    ],
  },
  {
    date: '2026-11-18',
    version: 'v3.2.0',
    title: 'MCP 与外部用例查询',
    items: [
      '新增独立的只读 MCP Server；外部 AI Agent 使用各自的项目 API Key 查询授权项目、版本、用例和统计，支持游标翻页。',
      '外部 API 增加执行方式字段与筛选，支持人工和自动化用例同步。',
    ],
  },
  {
    date: '2026-11-18',
    version: 'v3.2.0',
    title: '用例维护与任务分配',
    items: [
      '测试类型统一为六类；新增执行方式及批量更新，筛选栏可折叠并对齐。',
      '用例详情支持成员直接备注、底部查看相关记录，以及按当前筛选列表切换上一条、下一条。',
      '自定义分配支持多选成员平均分配；成员进度将 N/A 计入已处理数量。',
    ],
  },
  {
    date: '2026-11-11',
    version: 'v3.1.1',
    title: '用例导出包含 ID',
    items: [
      '导出 Excel 或 CSV 时，第一列包含与用例列表一致的 ID；选中用例和按筛选条件导出均适用。',
    ],
  },
  {
    date: '2026-11-07',
    version: 'v3.1.0',
    title: '用例任务支持自定义分配',
    items: [
      '“模块分配情况”更名为“按模块分配”，原有按模块分配方式继续保留。',
      '新增“自定义分配”：可在当前项目的执行库版本中筛选用例，跨模块、跨页勾选具体用例并分配给项目成员。',
      '默认只显示待执行用例；分配已有执行结果的用例时，需在预览中单独确认重置。',
    ],
  },
  {
    date: '2026-11-05',
    version: 'v3.1.0',
    title: '外部测试用例只读 API 与执行详情',
    items: [
      '外部系统可按授权项目、基线库或执行库及版本只读查询用例和统计，并通过全量与增量接口定时同步。',
      '成员执行情况中的用例标题现在直接打开详情弹窗；关闭后仍保留原用例列表。',
    ],
  },
  {
    date: '2026-09-23',
    version: 'v3.0.1',
    title: '项目级用例类型管理',
    items: [
      '管理员可在基础配置中按项目维护用例类型，新建、编辑、筛选和导入会使用对应项目的类型配置。',
    ],
  },
  {
    date: '2026-09-10',
    version: 'v3.0.0',
    title: '小奥 AI 助手与只读查询',
    items: [
      '所有业务页面提供小奥 AI 助手浮窗入口；支持最小化后保留会话、Markdown 与流式回答、来源跳转，以及可横向滚动的数据表格。',
      'AI 支持基线库和执行库的测试用例、执行状态、分配情况、版本数量、统计与操作日志只读查询；项目或版本不明确时会给出可选范围。',
    ],
  },
  {
    date: '2026-09-10',
    version: 'v3.0.0',
    title: '模型、Skill 与用例详情体验',
    items: [
      '管理员可在系统内维护模型配置和多条 Markdown Skill 约束，回答时叠加通用与语义约束。',
      '用例详情的浏览模式支持成员备注维护，变更记录以更紧凑的时间线展示。',
    ],
  },
  {
    date: '2026-09-02',
    version: 'v2.1.0',
    title: '用例库与版本管理',
    items: [
      '原“用例管理”调整为“用例基线”，并新增独立的“用例执行”入口，分别用于维护基线库和执行库用例。',
      '版本管理、用例基线和用例执行均增加“版本归属”信息；原“测试库”统一更名为“基线库”，原“研发库”统一更名为“执行库”。',
      '用例基线支持按项目查看版本列表，进入版本后可查看该版本的用例详情；版本归属通过颜色进行区分。',
      '创建或编辑版本完成后，可直接前往对应的用例库继续导入用例。',
    ],
  },
  {
    date: '2026-09-02',
    version: 'v2.1.0',
    title: '导入与批量维护',
    items: [
      '从历史版本导入时，先选择来源项目；版本来源仅展示该项目下、且与所选导入类型匹配的版本。',
      '导入类型支持基线库和执行库，默认选择基线库；可选择导入所有，或组合使用按优先级导入、按用例类型导入、按模块导入。',
      '多个筛选条件可同时勾选，导入过程会自动去重，避免同一用例因多项条件重复导入。',
      '用例批量更新新增“用例类型”字段，便于集中维护用例分类。',
    ],
  },
  {
    date: '2026-09-02',
    version: 'v2.1.0',
    title: '工作台与使用体验',
    items: [
      '仪表盘支持按项目查看当前版本用例分布；项目切换后饼图、左侧版本标签和圆心中的用例总数同步更新，默认显示全部项目。',
      '最近操作的操作名称和内容统一使用中文；从用例链接进入详情后，关闭详情仍会保留并显示对应的用例列表。',
      '仪表盘新增全员可见的更新说明，并优化最近操作与更新说明之间的间距，避免卡片内容贴合。',
      '列表页的每页显示数量会被记住，返回页面或重新进入时保持上次选择。',
      '侧边导航按工作台、测试资产、基础配置、组织管理和系统分组，测试资产中包含用例基线与用例执行。',
    ],
  },
  {
    date: '2026-09-02',
    version: 'v2.1.0',
    title: '品牌与通知',
    items: [
      '登录页使用 AOTAI 标识，系统名称更新为“山东奥太测试用例管理系统”，并显示版本 v2.1.0。',
      '通知设置同时支持企业微信和飞书群机器人 Webhook；每个渠道可独立保存配置并发送测试消息。',
    ],
  },
]

const activeReleaseHistory = ref([])
const latestReleaseDate = computed(() => releaseNotes[0]?.date || '')
const isLatestRelease = note => note.date === latestReleaseDate.value && note.version === releaseNotes[0].version
const latestReleaseNotes = computed(() => releaseNotes.filter(isLatestRelease))
const historicalReleaseNotes = computed(() => releaseNotes.filter(note => !isLatestRelease(note)))
const projectOptions = computed(() => toDashboardProjectOptions(projects.value))
const currentDate = computed(() => new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  weekday: 'short',
}).format(new Date()))

const fetchData = async () => {
  loading.value = true
  try {
    const res = await getDashboardStats(buildDashboardChartParams(selectedProjectId.value, logFilter.value))
    projects.value = res.projects || []
    logs.value = res.logs || []
    userStats.value = res.user_stats || {}
    initChart(res.version_stats || [])
  } catch (error) {
    console.error('Failed to fetch dashboard stats', error)
  } finally {
    loading.value = false
  }
}

const fetchChart = async () => {
  chartLoading.value = true
  try {
    const res = await getDashboardStats(buildDashboardChartParams(selectedProjectId.value, logFilter.value))
    initChart(res.version_stats || [])
  } catch (error) {
    console.error('Failed to fetch version statistics', error)
  } finally {
    chartLoading.value = false
  }
}

const fetchLogs = async () => {
  logsLoading.value = true
  try {
    const res = await getDashboardStats({ log_range: logFilter.value })
    logs.value = res.logs || []
  } catch (error) {
    console.error('Failed to fetch dashboard logs', error)
  } finally {
    logsLoading.value = false
  }
}

const initChart = (data) => {
  if (!chartRef.value) return
  if (!chartInstance) chartInstance = echarts.init(chartRef.value)

  const chartData = Array.isArray(data) ? data : []
  chartInstance.clear()

  if (chartData.length === 0) {
    chartInstance.setOption({
      title: {
        text: '暂无版本数据',
        left: 'center',
        top: 'center',
        textStyle: { color: '#909399', fontWeight: 'normal', fontSize: 14 },
      },
    })
    return
  }

  chartInstance.setOption({
    color: ['#2494e8', '#55c6f2', '#4db6ac', '#7185a1', '#e5aa52'],
    tooltip: { trigger: 'item', formatter: '{b}<br/>用例数：{c}<br/>占比：{d}%' },
    title: {
      text: String(chartData.reduce((total, item) => total + Number(item.value || 0), 0)),
      subtext: '用例总数',
      left: '70%',
      top: '40%',
      textAlign: 'center',
      textStyle: { color: '#1f2937', fontSize: 22, fontWeight: 600 },
      subtextStyle: { color: '#8b95a7', fontSize: 12 },
    },
    legend: {
      type: 'scroll',
      orient: 'vertical',
      left: 18,
      top: 'middle',
      bottom: 20,
      width: 230,
      itemWidth: 8,
      itemHeight: 8,
      itemGap: 12,
      textStyle: {
        color: '#667085',
        fontSize: 12,
        width: 198,
        overflow: 'truncate',
      },
    },
    series: [
      {
        name: '版本用例分布',
        type: 'pie',
        radius: ['40%', '60%'],
        center: ['70%', '50%'],
        itemStyle: { borderColor: '#fff', borderWidth: 1 },
        label: { show: false },
        data: chartData,
      },
    ],
  })
}

const getProjectRoleLabel = (role) => (role === 'Owner' ? '负责人' : '成员')
const getProjectStatusLabel = (status) => (status === 'active' ? '进行中' : '已归档')

const logActionLabels = {
  Create: '新建',
  Update: '更新',
  Delete: '删除',
  Import: '导入',
  Restore: '恢复',
  Login: '登录',
  'Create Project': '新建项目',
  'Update Project': '更新项目',
  'Delete Project': '删除项目',
  'Create Version': '新建版本',
  'Update Version': '更新版本',
  'Delete Version': '删除版本',
}

const logContentLabels = {
  'Created test case': '创建测试用例',
  'Moved to Recycle Bin': '已移入回收站',
  'Restored from Recycle Bin': '已从回收站恢复',
  'Imported via file': '通过文件导入',
  'Batch moved to Recycle Bin': '批量移入回收站',
  'User logged in successfully': '登录成功',
}

const logFieldLabels = {
  module: '模块',
  test_item: '测试项',
  title: '用例标题',
  preconditions: '前置条件',
  steps: '测试步骤',
  test_data: '测试数据',
  test_device: '测试设备',
  expected: '预期结果',
  priority: '优先级',
  type: '用例类型',
  status: '执行状态',
  version: '版本',
  project: '项目',
  assigned_to: '指派人',
}

const getLogActionLabel = (action = '') => {
  const value = String(action).trim()
  if (!value) return '-'
  return logActionLabels[value] || logActionLabels[value.charAt(0).toUpperCase() + value.slice(1).toLowerCase()] || value
}

const getLogContent = (content = '') => {
  const value = String(content).trim()
  if (!value) return '-'
  if (logContentLabels[value]) return logContentLabels[value]

  const importedFromVersion = value.match(/^Imported from version (.+)$/)
  if (importedFromVersion) return `从版本 ${importedFromVersion[1]} 导入`

  const assignedTo = value.match(/^Assigned to (.+)$/)
  if (assignedTo) return `已分配给 ${assignedTo[1]}`

  const projectActivity = value.match(/^(Created|Updated|Deleted) project "(.+)"$/)
  if (projectActivity) {
    return `${{ Created: '创建', Updated: '更新', Deleted: '删除' }[projectActivity[1]]}项目“${projectActivity[2]}”`
  }

  const versionCreated = value.match(/^Created version "(.+)" for project "(.+)"$/)
  if (versionCreated) return `在项目“${versionCreated[2]}”中创建版本“${versionCreated[1]}”`

  const versionUpdated = value.match(/^Updated version "(.+)"$/)
  if (versionUpdated) return `更新版本“${versionUpdated[1]}”`

  const versionDeleted = value.match(/^Deleted version "(.+)" from project "(.+)"$/)
  if (versionDeleted) return `从项目“${versionDeleted[2]}”中删除版本“${versionDeleted[1]}”`

  if (value.startsWith('Batch update:')) return '批量更新用例'

  return value.split('\n').map((item) => {
    const change = item.match(/^(\w+):\s*(.+)\s+->\s+(.+)$/)
    if (!change) return item
    return `${logFieldLabels[change[1]] || change[1]}：${change[2]} → ${change[3]}`
  }).join('；')
}

const getLogType = (action = '') => {
  if (action.includes('Create') || action.includes('Import')) return 'success'
  if (action.includes('Update') || action.includes('Edit')) return 'warning'
  if (action.includes('Delete')) return 'danger'
  return 'info'
}

const formatDate = (dateStr) => (dateStr ? new Date(dateStr).toLocaleString() : '-')
const openTestCase = (row) => router.push({
  name: 'ProjectTestCaseList',
  params: { projectId: row.project_id },
  query: {
    version: row.version_id || undefined,
    library: row.library || undefined,
    versionName: row.version_name || undefined,
    caseId: row.test_case_id,
  },
})
const handleResize = () => chartInstance?.resize()

onMounted(() => {
  fetchData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
})
</script>

<style scoped>
.dashboard {
  position: relative;
  min-height: 100%;
  padding-bottom: 24px;
  background:
    linear-gradient(180deg, #edf2f8 0, #f7f9fc 280px, #f4f7fb 100%);
  color: #12243a;
}

.panel-heading,
.chart-filter {
  display: flex;
  align-items: center;
}

.dashboard-hero {
  position: relative;
  display: grid;
  grid-template-columns: minmax(240px, 0.85fr) minmax(0, 1.5fr);
  grid-template-rows: auto auto;
  gap: 12px 28px;
  overflow: hidden;
  min-height: 164px;
  margin-bottom: 20px;
  padding: 20px 24px 18px;
  border: 1px solid rgba(149, 198, 238, 0.25);
  border-radius: 10px;
  background:
    radial-gradient(circle at 85% 0%, rgba(74, 183, 255, 0.22), transparent 30%),
    radial-gradient(circle at 12% 100%, rgba(13, 99, 174, 0.3), transparent 42%),
    linear-gradient(118deg, #122b46 0%, #183b61 54%, #1d4b76 100%);
  box-shadow: 0 18px 40px rgba(18, 43, 70, 0.16);
}

.hero-grid {
  position: absolute;
  inset: 0;
  opacity: 0.06;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.9) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.9) 1px, transparent 1px);
  background-size: 28px 28px;
  pointer-events: none;
}

.hero-content,
.hero-actions,
.metric-grid {
  position: relative;
  z-index: 1;
}

.hero-content {
  grid-row: 1 / -1;
  align-self: center;
}

.hero-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #9edbff;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
}

.hero-kicker span {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #58c6f3;
  box-shadow: 0 0 0 5px rgba(88, 198, 243, 0.12);
}

.hero-content h2,
.panel-heading h3 {
  margin: 0;
  color: #12243a;
}

.hero-content h2 {
  margin-top: 10px;
  color: #f7fbff;
  font-size: 24px;
  font-weight: 650;
  letter-spacing: -0.03em;
  line-height: 1.22;
}

.hero-content h2 span {
  margin-left: 10px;
  color: #6fd4ff;
}

.hero-content p {
  max-width: 360px;
  margin: 8px 0 0;
  color: #c6d6e7;
  font-size: 13px;
  line-height: 1.55;
}

.hero-actions {
  grid-column: 2;
  grid-row: 1;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  align-self: start;
  gap: 14px;
}

.hero-date {
  color: #b7ccdf;
  font-size: 12px;
}

.hero-refresh {
  min-height: 34px;
  border-color: rgba(184, 220, 245, 0.35);
  background: rgba(255, 255, 255, 0.08);
  color: #eaf6ff;
}

.hero-refresh:hover,
.hero-refresh:focus-visible {
  border-color: #7cd3fa;
  background: rgba(109, 207, 255, 0.16);
  color: #fff;
}

.panel-heading span {
  display: block;
  margin-top: 4px;
  color: #8b95a7;
  font-size: 13px;
}

.metric-grid {
  grid-column: 2;
  grid-row: 2;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  align-self: end;
}

.metric-card {
  position: relative;
  min-height: 64px;
  padding: 11px 14px;
  overflow: hidden;
  border: 1px solid rgba(184, 220, 245, 0.18);
  border-radius: 10px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.12), rgba(255, 255, 255, 0.045));
}

.metric-card::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 3px;
  background: #58c6f3;
  content: '';
}

.metric-updated::before { background: #4db6ac; }
.metric-executed::before { background: #f0b45b; }

.section-row,
.release-notes-card {
  margin-bottom: 18px;
}

.recent-logs-card {
  margin-bottom: 18px;
}

.panel-card {
  overflow: hidden;
  border: 1px solid #dce6f0;
  border-radius: 10px;
  box-shadow: 0 8px 22px rgba(39, 72, 107, 0.05);
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.panel-card:hover {
  border-color: #c5d8ea;
  box-shadow: 0 12px 28px rgba(39, 72, 107, 0.08);
}

.panel-card :deep(.el-card__body) {
  padding: 0;
}

.overview-label {
  display: block;
  color: #b8d1e7;
  font-size: 12px;
  letter-spacing: 0.04em;
}

.overview-value {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 6px;
}

.overview-value strong {
  color: #fff;
  font-size: 24px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.overview-value em {
  color: #a8c4da;
  font-size: 12px;
  font-style: normal;
}

.panel-heading {
  min-height: 70px;
  justify-content: space-between;
  padding: 14px 20px;
  border-bottom: 1px solid #eaecf0;
}

.panel-heading h3 {
  position: relative;
  padding-left: 12px;
  font-size: 16px;
  font-weight: 600;
}

.panel-heading h3::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 16px;
  border-radius: 2px;
  background: #2494e8;
  content: '';
  transform: translateY(-50%);
}

.panel-heading b {
  min-width: 26px;
  height: 26px;
  border-radius: 13px;
  background: #f0f6ff;
  color: #2877c9;
  font-size: 13px;
  font-weight: 600;
  line-height: 26px;
  text-align: center;
}

.release-visibility {
  border-color: #dbeafe;
  background: #eff6ff;
  color: #2563eb;
}

.release-notes-list {
  padding: 4px 20px;
}

.release-history {
  margin-top: 8px;
  border-top: 1px solid #edf0f4;
  border-bottom: 0;
}

.release-history :deep(.el-collapse-item__header) {
  min-height: 42px;
  padding: 0;
  border-bottom: 0;
  background: transparent;
}

.release-history :deep(.el-collapse-item__wrap) {
  border-bottom: 0;
  background: transparent;
}

.release-history-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.release-history-title strong {
  color: #475467;
  font-size: 14px;
  font-weight: 600;
}

.release-history-title span {
  overflow: hidden;
  color: #98a2b3;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.release-history-list {
  padding: 0 0 4px;
}

.release-note {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr);
  gap: 20px;
  padding: 18px 0;
}

.release-note + .release-note {
  border-top: 1px solid #edf0f4;
}

.release-date {
  color: #667085;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  line-height: 24px;
}

.release-note-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.release-note-title strong {
  color: #344054;
  font-size: 14px;
  font-weight: 600;
}

.release-note-title :deep(.el-tag) {
  border-color: #e5e7eb;
  background: #f8fafc;
  color: #667085;
}

.release-note ul {
  display: grid;
  gap: 6px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.release-note li {
  position: relative;
  padding-left: 12px;
  color: #667085;
  font-size: 13px;
  line-height: 20px;
}

.release-note li::before {
  position: absolute;
  top: 8px;
  left: 0;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #60a5fa;
  content: '';
}

.dashboard-card :deep(.el-table) {
  --el-table-border-color: #eaecf0;
  --el-table-header-bg-color: #fafbfc;
  --el-table-row-hover-bg-color: #f7faff;
}

.dashboard-card :deep(.el-table th.el-table__cell) {
  color: #667085;
  font-weight: 500;
}

.dashboard-card :deep(.el-table td.el-table__cell) {
  color: #344054;
}

.dashboard-card :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.dashboard-card :deep(.el-table td.el-table__cell),
.dashboard-card :deep(.el-table th.el-table__cell) {
  border-bottom-color: #edf0f4;
}

.project-tag,
.log-action {
  border-color: #e5e7eb;
  background: #f8fafc;
  color: #667085;
}

.project-tag.is-active {
  border-color: #dbeafe;
  background: #eff6ff;
  color: #2563eb;
}

.log-action.is-danger {
  border-color: #fee2e2;
  background: #fef2f2;
  color: #b42318;
}

.log-heading :deep(.el-radio-button__inner) {
  padding: 6px 10px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  box-shadow: none;
  color: #667085;
}

.log-heading :deep(.el-radio-button:first-child .el-radio-button__inner),
.log-heading :deep(.el-radio-button:last-child .el-radio-button__inner) {
  border-radius: 4px;
}

.log-heading :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  background: #eff6ff;
  box-shadow: none;
  color: #2563eb;
}

.chart-filter :deep(.el-select) { width: 184px; }
.version-chart { width: 100%; height: 320px; }

@media (prefers-reduced-motion: reduce) {
  .panel-card {
    transition: none;
  }

  .panel-card:hover {
    transform: none;
  }
}

@media (max-width: 767px) {
  .dashboard { padding-bottom: 16px; }
  .dashboard-hero { grid-template-columns: 1fr; gap: 20px; min-height: 0; padding: 24px 20px 20px; }
  .hero-content { grid-row: auto; }
  .hero-content h2 { font-size: 26px; }
  .hero-content h2 span { display: block; margin: 3px 0 0; }
  .hero-actions { grid-column: auto; grid-row: auto; align-self: auto; justify-content: space-between; }
  .metric-grid { grid-column: auto; grid-row: auto; grid-template-columns: 1fr; gap: 8px; }
  .metric-card { min-height: 72px; padding: 14px 16px; }
  .section-row :deep(.el-col + .el-col) { margin-top: 18px; }
  .panel-heading { align-items: flex-start; flex-wrap: wrap; gap: 12px; }
  .release-notes-list { padding: 2px 20px; }
  .release-note { grid-template-columns: 1fr; gap: 6px; }
  .chart-filter { width: 100%; }
  .chart-filter :deep(.el-select) { width: 100%; }
  .version-chart { height: 340px; }
}
</style>

<template>
  <el-dialog :model-value="modelValue" title="新建自动化任务" class="automation-task-form" width="min(880px, 96vw)"
    align-center destroy-on-close :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving"
    @open="initialize" @update:model-value="$emit('update:modelValue', $event)">
    <el-form label-position="top" :disabled="saving" @submit.prevent>
      <section>
        <div class="section-head">
          <h3>任务信息</h3>
          <span v-if="initial?.plan" class="note">执行计划　{{ initial.plan.name }} · R{{ initial.plan.revision }}</span>
        </div>
        <div class="task-fields">
          <el-form-item label="任务名称" required>
            <el-input v-model="form.name" maxlength="120" clearable placeholder="例如：工件库回归" />
          </el-form-item>
          <el-form-item label="项目" :required="!initial?.plan">
            <el-select v-model="form.project" :disabled="!!initial?.plan" filterable placeholder="请选择项目"
              no-data-text="暂无可用项目" @change="changeProject">
              <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="执行库版本" :required="!initial?.plan">
            <el-select v-model="form.version" :disabled="!!initial?.plan" filterable :placeholder="versions.length ? '请选择执行库版本' : '当前项目暂无执行库版本'"
              no-data-text="当前项目暂无执行库版本" @change="changeVersion">
              <el-option v-for="version in versions" :key="version.id" :label="version.name" :value="version.id" />
            </el-select>
          </el-form-item>
        </div>
      </section>

      <section>
        <div class="section-head">
          <h3>
            <span>执行环境<HelpHint title="执行环境">
              <div v-if="!selectedNode">选择执行节点后，可在这里查看启动方式和模型配置。</div>
              <div v-else class="environment-help">
                <template v-if="parallel">
                  <div>{{ form.nodes.length }} 个节点并行执行，每个节点运行全部 {{ form.cases.length }} 条用例，分别生成报告。</div>
                  <div v-for="node in selectedNodes" :key="node.id">
                    <b>{{ node.name }}</b> · {{ node.hostname || node.platform }}<br>
                    {{ node.android_package || node.windows_launch?.path || (node.agent_version?.endsWith('/simulator') ? '端口模拟器' : '手动启动') }}
                  </div>
                </template>
                <div v-else-if="isAndroid">执行器通过 ADB 自动启动 {{ selectedNode.android_package }}。</div>
                <div v-else-if="selectedNode.windows_launch">
                  <b>软件启动路径</b><br>{{ selectedNode.windows_launch.path }}
                </div>
                <div v-else>{{ nodeLabel(selectedNode) }}</div>
                <div v-if="hasWindowInput">Windows 使用隐式点击，不移动系统鼠标。请保持目标窗口打开，不要最小化。</div>
                <template v-if="visionModel?.name">
                  <div><b>平台视觉模型</b>　{{ visionModel.name }} · {{ visionModel.family }}</div>
                  <div v-for="setting in modelSettings" :key="setting.nodes.join(',')">
                    <span v-if="modelSettings.length > 1">{{ setting.nodes.join('、') }} · </span>
                    请求超时 {{ setting.model.timeout_seconds }} 秒
                    <span v-if="setting.model.midscene_defaults"> · Midscene 默认设置</span>
                    <span v-if="setting.model.step_timeout_seconds"> · 单步超时 {{ setting.model.step_timeout_seconds }} 秒</span>
                  </div>
                  <div>执行器领取任务时确定模型，测试截图将发送给该模型。</div>
                </template>
              </div>
            </HelpHint></span>
          </h3>
          <div class="node-actions">
            <el-button link type="primary" :icon="Refresh" :loading="refreshingNodes" @click="$emit('refresh-nodes')">刷新节点</el-button>
            <el-button v-if="canManageNodes && !parallel && (selectedNode?.windows_launch || isAndroid)"
              link type="primary" :icon="Download" @click="connectionNode = selectedNode">下载执行器</el-button>
            <el-button v-if="!parallel && selectedNode && !isAndroid" link :disabled="!form.project"
              @click="openConfig(selectedNode)">手动配置</el-button>
            <el-dropdown v-else-if="parallel && !isAndroid" trigger="click" :disabled="!form.project || saving" @command="openConfig">
              <el-button link type="primary" :icon="Download" :disabled="!form.project">
                下载手动配置<el-icon class="el-icon--right"><ArrowDown /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item v-for="node in configNodes" :key="node.id" :command="node">{{ node.name }}</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>
        <el-form-item label="执行方式">
          <el-radio-group v-model="form.mode">
            <el-radio-button value="ai">AI 执行</el-radio-button>
            <el-radio-button value="hybrid">混合执行</el-radio-button>
            <el-radio-button value="script">仅脚本</el-radio-button>
          </el-radio-group>
          <p v-if="form.mode !== 'ai'" class="notice">仅使用当前版本已确认的脚本。{{ form.mode === 'hybrid' ? '脚本失败或异常时，重启软件后由 AI 从前置条件开始执行，最终以 AI 结果为准。重启不会撤销已写入的数据。未关联的用例直接由 AI 执行。' : '缺少关联时无法提交，脚本失败后不切换 AI。' }}</p>
        </el-form-item>
        <div class="task-fields">
          <el-form-item class="node-field" :class="{ 'full-width': isAndroid && !needsDevice }" label="执行节点（可多选）" required>
            <el-select v-model="form.nodes" multiple collapse-tags collapse-tags-tooltip :max-collapse-tags="2" filterable clearable aria-label="执行节点"
              :placeholder="availableNode ? '请选择执行节点' : '暂无可用执行节点'" no-data-text="暂无已注册节点">
              <el-option v-for="node in matchingNodes" :key="node.id" :label="nodeLabel(node)" :value="node.id" :disabled="!node.selectable && !canConfigure(node)" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="!isAndroid || needsDevice" label="测试设备（仅记录）" :required="deviceRequired">
            <el-select v-model="form.device" clearable placeholder="选择项目测试设备" no-data-text="当前项目暂无测试设备">
              <el-option v-for="device in devices" :key="device.id" :label="device.name" :value="device.id" />
            </el-select>
          </el-form-item>
        </div>
        <p v-if="!availableNode && !selectedNode?.windows_launch" class="notice">
          请连接 Windows 节点或当前项目的 Android 节点。
          <router-link v-if="canManageNodes" :to="{ name: 'ExecutionNodeList' }">管理执行节点</router-link>
        </p>
        <p v-for="node in unavailableNodes" :key="node.id" class="notice warning" role="alert">
          {{ node.name }} · {{ node.unavailable_reason || '节点不可用' }}。
          <template v-if="canConfigure(node)">请在测试主机启动专属执行器，再刷新节点。</template>
        </p>
        <el-alert v-if="runnerWarnings.length" type="warning" :closable="false" show-icon
          :title="runnerWarnings.join('')" description="请在空闲时按 Ctrl+C 停止旧执行器，升级后重新复制启动命令运行并刷新节点。" />
        <el-alert v-if="visionModel?.error" type="warning" :closable="false" show-icon :title="visionModel.error" />
      </section>
    </el-form>

    <section class="case-scope">
      <div class="section-head">
        <h3>用例范围</h3>
        <span class="scope-count">已选 <strong>{{ selectedModuleCount }}</strong> 个模块，<strong>{{ form.cases.length }}</strong> 条用例</span>
        <span v-if="initial?.plan" class="note">用例失败后 · {{ failureStrategies[initial.plan.failure_strategy ?? 'continue'] }}</span>
      </div>
      <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
      <div v-else v-loading="loading" class="module-list">
        <table class="module-table" aria-label="自动化用例模块">
          <thead>
            <tr>
              <th scope="col">{{ initial?.plan ? '计划模块' : '选择模块' }}</th>
              <th scope="col">用例条数</th>
              <th scope="col">自主探索<HelpHint title="自主探索"
                help="模块内所选用例全部通过后才开始探索。默认 3 轮，可设置 1–5 轮，每个模块限时 180 秒。可指定最多 5 个只读控件，每个只展开一次，其余轮次只观察画面。留空时全程只观察。" /></th>
            </tr>
          </thead>
          <tbody v-for="row in tableRows" :key="row.module">
            <tr>
              <td>
                <span v-if="initial?.plan">{{ row.name }}</span>
                <el-checkbox v-else :model-value="row.selectedCount === row.case_ids.length" :indeterminate="row.partial"
                  :disabled="saving" :aria-label="row.name" :title="row.name" @change="toggleModule(row, $event)">
                  {{ row.name }}
                </el-checkbox>
              </td>
              <td>{{ row.partial ? row.selectedCount + ' / ' : '' }}{{ row.case_ids.length }}</td>
              <td>
                <el-switch v-if="row.exploration" v-model="row.exploration.enabled" :disabled="saving"
                  :aria-label="row.name + '自主探索'" />
                <el-switch v-else disabled :aria-label="row.name + '自主探索'"
                  :title="row.module?.trim() ? '请先选中模块' : '未分模块的用例无法探索'" />
              </td>
            </tr>
            <tr v-if="row.exploration?.enabled" v-reveal-options>
              <td colspan="3" class="exploration">
                <div class="explore-fields">
                  <label>探索轮次
                    <el-input-number v-model="row.exploration.rounds" :min="1" :max="5" :precision="0"
                      :disabled="saving" :aria-label="row.name + '探索轮次'" controls-position="right" />
                  </label>
                  <label>探索目标（选填）
                    <el-input v-model="row.exploration.goal" type="textarea" :autosize="{ minRows: 1, maxRows: 3 }" resize="none"
                      maxlength="500" :disabled="saving" :aria-label="row.name + '探索目标'" :placeholder="defaultGoal" />
                  </label>
                  <label>允许展开的控件（选填）
                    <el-input v-model="row.exploration.controls" :disabled="saving" maxlength="210"
                      :aria-label="row.name + '允许展开的控件'" placeholder="最多 5 个，用逗号分隔" />
                  </label>
                </div>
              </td>
            </tr>
          </tbody>
          <tbody v-if="!tableRows.length">
            <tr><td colspan="3" class="empty">{{ loading ? '正在加载模块' : form.version ? '当前版本暂无自动化用例' : '请选择执行库版本' }}</td></tr>
          </tbody>
        </table>
      </div>
      <p v-if="specError" class="spec-error" role="alert">{{ specError }}</p>
    </section>

    <section v-if="preview" ref="previewBlock" class="preview-block">
      <div class="section-head">
        <h3>预检结果</h3>
        <span class="scope-count">共 {{ preview.cases.length }} 条用例</span>
      </div>
      <ul v-if="preview.issues.length" class="preview-issues"><li v-for="issue in preview.issues" :key="issue">{{ issue }}</li></ul>
      <p v-if="preview.cases.some(row => row.preparation?.mode === 'goal')" class="notice warning">
        前置准备可按用例登录、增删数据、提交业务操作或操作设备。请核对前置条件和目标环境。
      </p>
      <template v-if="preview.page_recovery">
        <p v-if="preview.page_recovery.unsupported.length < form.nodes.length" class="notice">
          每条用例开始前检查页面，包括未填前置条件的用例。最多恢复 {{ preview.page_recovery.max_actions }} 次，限时 {{ preview.page_recovery.timeout_seconds }} 秒。无法安全恢复时暂停任务。
        </p>
        <p v-if="preview.page_recovery.unsupported.length" class="notice warning">
          {{ preview.page_recovery.unsupported.join('、') }} 不执行页面恢复。此功能需要 Midscene 执行器 v1.36 或更高版本。
        </p>
      </template>
      <el-table :data="preview.cases" border size="small" max-height="190">
        <el-table-column prop="title" label="用例" min-width="190" />
        <el-table-column v-if="form.mode !== 'ai'" label="执行方式" width="156">
          <template #default="{ row }"><el-tag :type="row.script ? 'success' : 'info'">{{ row.script?.key || (form.mode === 'script' ? '未关联' : 'AI') }}</el-tag>
            <div v-if="row.script">{{ row.script.commit.slice(0, 8) }}<div v-if="row.script.ai_fallback">失败 → 重启 → AI</div></div></template>
        </el-table-column>
        <el-table-column label="前置准备" width="142">
          <template #default="{ row }">
            <span v-if="row.script && !row.script.ai_fallback">由脚本准备</span><span v-else-if="row.preparation">{{ row.preparation.planner === 'midscene' ? 'Midscene' : '自动' }} · 每条 {{ row.preparation.timeout_seconds }} 秒 / {{ row.preparation.max_actions }} 次</span>
            <span v-else>{{ row.has_preconditions ? '仅检查前置条件' : '—' }}</span>
            <div v-if="row.preparation?.skill_scope">按 Skill 自动准备 {{ row.preparation.skill_scope.ip || '' }}</div>
            <div v-else-if="row.preparation?.sensor">首次连接时仅允许 {{ row.preparation.sensor.ip || '唯一授权设备，多台时停止' }}</div>
            <div v-else-if="row.preparation?.sensor_check_reason">仅核对连接状态。{{ row.preparation.sensor_check_reason }}</div>
            <div v-if="row.preparation?.list_mode">{{ listLabels[row.preparation.list_mode] }}</div>
          </template>
        </el-table-column>
        <el-table-column label="匹配的已发布技能" min-width="180">
          <template #default="{ row }">{{ row.skills.map(skill => `${skill.name} · 修订 ${skill.number}`).join('、') || '—' }}</template>
        </el-table-column>
        <el-table-column label="验证方式" width="124">
          <template #default="{ row }">{{ row.script?.ai_fallback ? '脚本优先，失败转 AI' : row.script ? '脚本断言' : verificationLabels[row.verification] || '跟随执行器' }}</template>
        </el-table-column>
        <el-table-column v-if="preview.cases.some(item => item.midscene_yaml)" label="执行脚本" width="120">
          <template #default="{ row }">
            <MidsceneYaml v-if="row.midscene_yaml" :key="row.id" :item="row" />
          </template>
        </el-table-column>
      </el-table>
    </section>

    <NodeConnectionDialog v-if="connectionNode" :node="connectionNode"
      :status="connectionNode.online ? { type: 'success', label: '在线' } : { type: 'info', label: '待连接' }"
      @closed="connectionNode = null" :download-only="true" />
    <el-dialog v-model="configOpen" title="执行器配置" width="min(510px, 95vw)" append-to-body>
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="执行方式">
          <el-radio-group v-model="engine">
            <el-radio value="midscene-desktop">Midscene 桌面</el-radio>
            <el-radio value="simulator" :disabled="!!initial?.plan || !!configNode?.windows_launch">端口模拟器</el-radio>
          </el-radio-group>
        </el-form-item>
        <template v-if="engine === 'midscene-desktop'">
          <el-form-item v-if="configNode?.windows_launch" label="软件启动路径">
            <el-input :model-value="configNode.windows_launch.path" readonly />
          </el-form-item>
          <el-form-item v-else label="目标软件名称" required>
            <el-input v-model="desktop.targetName" placeholder="填写目标窗口的完整标题" />
          </el-form-item>
          <el-form-item label="环境就绪条件">
            <el-input v-model="desktop.readyCondition" type="textarea" :rows="3" placeholder="软件主窗口已打开，界面加载完成，没有阻塞操作的弹窗。" />
          </el-form-item>
          <span class="node-hint">视觉模型由「系统设置 → AI模型管理」统一配置。保存文件后，复制执行节点的桌面执行器命令启动。</span>
        </template>
        <span v-else class="node-hint">仅运行内置端口示例，不执行桌面检查。</span>
        <div class="node-hint">平台随任务下发用例版本。同一项目切换用例版本时，无需重新下载配置。</div>
      </el-form>
      <template #footer>
        <el-button @click="configOpen = false">取消</el-button>
        <el-button type="primary" :disabled="engine === 'midscene-desktop' && !configNode?.windows_launch && !desktop.targetName.trim()" @click="downloadConfig">下载配置</el-button>
      </template>
    </el-dialog>
    <template #footer>
      <div class="task-footer">
        <div v-if="checkStatus" class="check-status" role="status" :class="{ passed: previewPassed, warning: preview?.issues.length }">
          <el-icon><CircleCheckFilled v-if="previewPassed" /><WarningFilled v-else-if="preview?.issues.length" /><InfoFilled v-else /></el-icon>
          <span>{{ checkStatus }}</span>
        </div>
        <div class="footer-actions">
          <el-button :disabled="saving" @click="$emit('update:modelValue', false)">取消</el-button>
          <el-button :type="previewPassed ? 'default' : 'primary'" :disabled="!canSubmit" :loading="checking" @click="checkTask">预检</el-button>
          <el-button :type="previewPassed ? 'primary' : 'default'" :disabled="!canSubmit || !previewPassed" :loading="saving" @click="saveTask">提交任务</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ArrowDown, CircleCheckFilled, Download, InfoFilled, Refresh, WarningFilled } from '@element-plus/icons-vue'
import HelpHint from '@/components/HelpHint.vue'
import { ElMessage } from 'element-plus'
import { canAccessRoute, executionNodeAccess } from '@/router/permissions'
import { listLabels, verificationLabels } from './skillRules'
import { failureStrategies } from './planUi'
import NodeConnectionDialog from './NodeConnectionDialog.vue'
import { buildRunnerConfig } from './nodeCommand'
import MidsceneYaml from './MidsceneYaml.vue'
import { defaultGoal, explorationError, explorationRows, explorationSpecs } from './moduleExploration'
import { createAutomationTask, getAutomationModules, previewAutomationTask } from '@/api/automationTasks'
import { getTestDevices } from '@/api/testDevices'

const props = defineProps({ modelValue: Boolean, projects: Array, nodes: Array, initial: Object, refreshingNodes: Boolean })
const emit = defineEmits(['update:modelValue', 'created', 'refresh-nodes'])
const form = reactive({ mode: 'ai', name: '', project: null, version: null, nodes: [], device: null, cases: [], explorations: [] })
const loading = ref(false)
const saving = ref(false)
const checking = ref(false)
const loadError = ref('')
const devices = ref([])
const modules = ref([])
const preview = ref(null)
const previewBlock = ref(null)
const checkedBefore = ref(false)
const configOpen = ref(false)
const configNode = ref(null)
const engine = ref('simulator')
const desktop = reactive({ targetName: '', readyCondition: '' })
// Keep newly opened settings visible even when the module is the last row in the scroll area.
const vRevealOptions = {
  mounted(row) { row.scrollIntoView({ block: 'nearest' }) },
}
let moduleRequest = 0
let selectionRevision = 0

const versions = computed(() => (props.projects.find(project => project.id === form.project)?.versions ?? [])
  .filter(version => version.category === 'dev_library'))
const matchingNodes = computed(() => props.nodes.filter(node =>
  (node.platform !== 'android' || node.android_project === form.project) &&
  (!node.windows_launch || node.windows_project === form.project)))
const canConfigure = node => (node?.windows_launch || node?.platform === 'android') && node.is_enabled
const availableNode = computed(() => matchingNodes.value.find(node => node.selectable))
const defaultNode = computed(() => availableNode.value ?? matchingNodes.value.find(canConfigure))
const selectedNodes = computed(() => matchingNodes.value.filter(node => form.nodes.includes(node.id)))
const unavailableNodes = computed(() => selectedNodes.value.filter(node => !node.selectable))
const selectedNode = computed(() => selectedNodes.value[0])
const configNodes = computed(() => selectedNodes.value.filter(node => node.platform !== 'android'))
const parallel = computed(() => form.nodes.length > 1)
const isLegacy = node => node.vision_model && /^automation-runner\/1\.[01]\//.test(node.agent_version)
const modelSettings = computed(() => {
  const groups = new Map()
  for (const node of selectedNodes.value) {
    const model = node.vision_model
    if (!model || isLegacy(node)) continue
    const key = [model.midscene_defaults, model.timeout_seconds, model.step_timeout_seconds].join('/')
    if (!groups.has(key)) groups.set(key, { model, nodes: [] })
    groups.get(key).nodes.push(node.name)
  }
  return [...groups.values()]
})
const visionModel = computed(() => form.mode === 'script' ? undefined : modelSettings.value[0]?.model)
const hasWindowInput = computed(() => selectedNodes.value.some(node => {
  const match = /^automation-runner\/1\.(\d+)(?:\.\d+)?\/midscene-desktop$/.exec(node.agent_version)
  return match && Number(match[1]) >= 5
}))
const runnerWarnings = computed(() => selectedNodes.value.flatMap(node => {
  const match = /^automation-runner\/1\.(\d+)(?:\.\d+)?\/(.+)$/.exec(node.agent_version)
  if (!match) return []
  const minor = Number(match[1])
  const issues = []
  const strategy = props.initial?.plan?.failure_strategy
  const strategyMinor = strategy === 'retry' ? 30 : 29
  if (['restart', 'retry', 'stop'].includes(strategy) && (minor < strategyMinor || !match[2].startsWith('midscene-'))) {
    issues.push(`该失败处理策略需要 Midscene 执行器 v1.${strategyMinor}.0 或更高版本`)
  }
  const minimum = specs.value.some(row => row.rounds > 1) ? 15 : 14
  if (specs.value.length && (minor < minimum || !match[2].startsWith('midscene-'))) issues.push('模块自主探索需要 Midscene 执行器 1.' + minimum + ' 或更高版本')
  if (minor < 13 && match[2].startsWith('midscene-')) issues.push('同模块用例会重复加载 Skill')
  if (minor < 21 && match[2].startsWith('midscene-')) issues.push('不支持新版前置条件逐步规划')
  if (minor < 22 && match[2].startsWith('midscene-')) issues.push('未启用步骤动作拦截和失败恢复权限检查')
  if (minor < 9 && match[2].startsWith('midscene-')) issues.push('最终验证只检查最后画面，无法区分证据不足与断言失败')
  if (minor < 7 && match[2].startsWith('midscene-')) issues.push('不支持平台单步超时设置')
  if (match[2] === 'midscene-desktop' && minor < 5) issues.push('仍会移动系统鼠标')
  if (match[2] === 'midscene-desktop' && minor < 4) issues.push('仍会检查软件版本')
  if (minor < 3) issues.push('仅支持停止整个任务')
  if (isLegacy(node)) issues.push('仍使用本机模型配置')
  return issues.length ? [`${node.name}（执行器 1.${minor}）${issues.join('，')}。`] : []
}))
const isAndroid = computed(() => selectedNodes.value.length > 0 && selectedNodes.value.every(node => node.platform === 'android'))
const deviceRequired = computed(() => !!props.initial?.plan?.items.some(item => item.policy?.require_device))
const needsDevice = computed(() => form.device || deviceRequired.value ||
  preview.value?.issues.some(issue => issue.includes('测试设备')))
const selectedNodeAvailable = computed(() => form.nodes.length && form.nodes.length === selectedNodes.value.length
  && selectedNodes.value.every(node => node.selectable))
const connectionNode = ref(null)
const canManageNodes = canAccessRoute(executionNodeAccess, localStorage.getItem('user_role'))
const canSubmit = computed(() => form.name.trim() && form.project && form.version && selectedNodeAvailable.value && form.cases.length
  && !visionModel.value?.error && !specError.value
  && !loading.value && !loadError.value && !checking.value && !saving.value)
const moduleRows = computed(() => {
  const selected = new Set(form.cases)
  const plan = props.initial?.plan
  let rows = modules.value
  if (plan) {
    const grouped = new Map()
    for (const item of plan.items) {
      if (!grouped.has(item.module)) grouped.set(item.module, { module: item.module, case_ids: [] })
      grouped.get(item.module).case_ids.push(item.id)
    }
    rows = [...grouped.values()]
  }
  return rows.map(row => {
    const selectedCount = row.case_ids.filter(id => selected.has(id)).length
    return { ...row, name: row.module || '未分模块', selectedCount, partial: selectedCount > 0 && selectedCount < row.case_ids.length }
  })
})

watch(moduleRows, rows => {
  const names = rows.filter(row => row.selectedCount && row.module?.trim()).map(row => row.module)
  form.explorations = explorationRows(names, form.explorations)
})
const tableRows = computed(() => {
  const byModule = new Map(form.explorations.map(row => [row.module, row]))
  return moduleRows.value.map(row => ({ ...row, exploration: byModule.get(row.module) }))
})
const specs = computed(() => explorationSpecs(form.explorations))
const specError = computed(() => explorationError(specs.value))

const selectedModuleCount = computed(() => moduleRows.value.filter(row => row.selectedCount).length)
const previewPassed = computed(() => !!preview.value && !preview.value.issues.length)
const checkStatus = computed(() => {
  if (saving.value) return '正在提交任务…'
  if (checking.value) return '正在预检…'
  if (previewPassed.value) return '预检通过，可以提交任务'
  if (preview.value) return `预检发现 ${preview.value.issues.length} 个问题，请修改后重新预检`
  if (!form.project) return '请选择项目'
  if (!form.version) return '请选择执行库版本'
  if (loading.value) return '正在加载用例模块…'
  if (loadError.value) return '无法加载用例模块'
  if (!form.name.trim()) return '请填写任务名称'
  if (!selectedNodeAvailable.value) return '请选择可用的执行节点'
  if (visionModel.value?.error) return '请检查平台视觉模型配置'
  if (!tableRows.value.length) return '当前版本暂无自动化用例'
  if (!form.cases.length) return '请选择要执行的用例模块'
  if (deviceRequired.value && !form.device) return '用例要求选择测试设备'
  if (specError.value) return '请检查自主探索设置'
  return checkedBefore.value ? '设置已变更，请重新预检' : ''
})

watch(form, () => {
  preview.value = null
  selectionRevision += 1
}, { flush: 'sync' })

watch(() => props.nodes, () => {
  preview.value = null
  selectionRevision += 1
  if (props.modelValue && form.nodes.length !== selectedNodes.value.length) {
    form.nodes = selectedNodes.value.map(node => node.id)
    ElMessage.warning('部分执行节点已移除，请重新核对选择。')
  }
})

function errorText(error, fallback) {
  const data = error.response?.data
  const messages = value => value && typeof value === 'object' ? Object.values(value).flatMap(messages)
    : typeof value === 'string' ? [value] : []
  return data && typeof data === 'object' ? messages(data).join('、') || fallback : fallback
}

function initialize() {
  checkedBefore.value = false
  const plan = props.initial?.plan
  const deviceIds = new Set(plan?.items.flatMap(item =>
    item.source.test_device_ids ?? [item.source.test_device_id]
  ).filter(Boolean))
  preview.value = null
  form.project = props.projects.some(project => project.id === props.initial?.project) ? props.initial.project : props.projects[0]?.id
  const midsceneNode = matchingNodes.value.find(node => node.selectable &&
    (node.platform === 'android' || node.agent_version?.endsWith('/midscene-desktop')))
  const version = versions.value.find(item => item.id === props.initial?.version)
  const node = plan && midsceneNode ? midsceneNode : defaultNode.value
  Object.assign(form, {
    mode: 'ai', name: plan?.name ?? '', version: version?.id ?? versions.value[0]?.id, explorations: [],
    nodes: node ? [node.id] : [],
    device: deviceIds.size === 1 ? [...deviceIds][0] : null,
    cases: plan ? plan.items.map(item => item.id) : version ? [...new Set(props.initial?.cases)] : [],
  })
  loadDevices()
  if (plan) {
    moduleRequest++
    loading.value = false
    loadError.value = ''
  } else loadModules()
}

async function loadDevices() {
  const project = form.project
  devices.value = []
  if (!project) return
  try {
    const result = await getTestDevices(project)
    if (project === form.project) {
      devices.value = result.filter(device => device.is_enabled)
      if (!devices.value.some(device => device.id === form.device)) form.device = null
    }
  } catch (error) {
    if (project === form.project) ElMessage.error(errorText(error, '加载测试设备失败'))
  }
}

function changeProject() {
  form.nodes = defaultNode.value ? [defaultNode.value.id] : []
  form.device = null
  form.version = versions.value[0]?.id
  loadDevices()
  changeVersion()
}

function changeVersion() {
  form.explorations = []
  form.cases = []
  loadModules()
}

async function loadModules() {
  const request = ++moduleRequest
  modules.value = []
  loadError.value = ''
  loading.value = Boolean(form.version)
  if (!form.version) return
  try {
    const result = await getAutomationModules({ project: form.project, version: form.version })
    if (request === moduleRequest) {
      modules.value = result
      if (form.cases.length) {
        const eligible = new Set(result.flatMap(row => row.case_ids))
        form.cases = form.cases.filter(id => eligible.has(id))
      }
    }
  } catch (error) {
    if (request === moduleRequest) loadError.value = errorText(error, '加载用例模块失败')
  } finally {
    if (request === moduleRequest) loading.value = false
  }
}

function toggleModule(row, selected) {
  const ids = new Set(row.case_ids)
  form.cases = selected ? [...new Set([...form.cases, ...ids])] : form.cases.filter(id => !ids.has(id))
}

function data() {
  const base = { project: form.project, version: form.version, name: form.name.trim(), device: form.device || null,
    explorations: specs.value, midscene_yaml: true, execution_mode: form.mode, routing: preview.value?.routing,
    ...(parallel.value ? { nodes: [...form.nodes] } : { node: form.nodes[0] }) }
  if (props.initial?.plan) {
    const plan = props.initial.plan
    return { ...base, plan: plan.id, plan_revision: plan.revision }
  }
  return { ...base, cases: [...form.cases] }
}

function nodeLabel(node) {
  if (canConfigure(node) && !node.selectable) return `${node.name}（${node.unavailable_reason}）`
  if (node.platform === 'android') return `${node.name}（Android${node.unavailable_reason ? ' · ' + node.unavailable_reason : ''}）`
  if (node.unavailable_reason) return `${node.name}（${node.unavailable_reason}）`
  if (node.agent_version?.endsWith('/midscene-desktop')) return `${node.name}（Midscene 桌面）`
  if (node.agent_version?.endsWith('/simulator')) return `${node.name}（端口模拟器）`
  return `${node.name}（${node.agent_version?.startsWith('automation-runner/') ? '执行器在线' : '心跳在线'}）`
}

function openConfig(node) {
  configNode.value = node
  const needsDesktop = preview.value?.cases.some(item => item.verification && item.verification !== 'auto')
  engine.value = props.initial?.plan || needsDesktop || node?.windows_launch || node?.agent_version?.endsWith('/midscene-desktop') ? 'midscene-desktop' : 'simulator'
  Object.assign(desktop, { targetName: '', readyCondition: '' })
  configOpen.value = true
}

function downloadConfig() {
  if (!form.project) return
  const config = buildRunnerConfig({
    platformUrl: window.location.origin, project: form.project, engine: engine.value,
    windowsLaunch: configNode.value?.windows_launch, targetName: desktop.targetName,
    readyCondition: desktop.readyCondition,
  })
  const blob = new Blob([JSON.stringify(config, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'automation-node.json'
  link.click()
  configOpen.value = false
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function checkTask() {
  if (!canSubmit.value) return
  checking.value = true
  preview.value = null
  const revision = selectionRevision
  try {
    const result = await previewAutomationTask(data())
    if (revision === selectionRevision && props.modelValue) {
      if (form.mode === 'hybrid' && result.cases.some(c => c.script && !c.script.ai_fallback)) {
        result.issues.push('平台后端尚未启用脚本失败后转 AI，请更新并重启后端服务再预检。')
      }
      preview.value = result
      checkedBefore.value = true
      await nextTick()
      requestAnimationFrame(() => previewBlock.value?.scrollIntoView({ block: 'start' }))
    }
  } catch (error) {
    ElMessage.error(errorText(error, '预检失败'))
  } finally {
    checking.value = false
  }
}

async function saveTask() {
  if (!canSubmit.value || !preview.value || preview.value.issues.length) return
  saving.value = true
  try {
    const task = await createAutomationTask(data())
    emit('update:modelValue', false)
    emit('created', task)
  } catch (error) {
    ElMessage.error(errorText(error, '提交任务失败'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
:global(body:has(.automation-task-form) .chat-launcher) { visibility: hidden; }
:global(.el-dialog.automation-task-form) {
  display: flex;
  flex-direction: column;
  padding: 0;
  max-height: 94vh;
  --el-dialog-border-radius: 8px;
}
:global(.automation-task-form > .el-dialog__header) {
  padding: 16px 46px 16px 22px;
  border-bottom: 1px solid var(--el-border-color-light);
  font-weight: 600;
}
:global(.automation-task-form > .el-dialog__header .el-dialog__headerbtn) { top: 5px; right: 6px; }
:global(.automation-task-form > .el-dialog__body) { overflow-y: auto; padding: 0 22px; }
:global(.automation-task-form > .el-dialog__footer) { padding: 13px 22px; border-top: 1px solid var(--el-border-color-light); }
section { padding: 16px 0; }
section + section, .case-scope { border-top: 1px solid var(--el-border-color-lighter); }
.section-head, .task-footer, .check-status, .node-actions {
  display: flex; align-items: center; gap: 8px 12px;
}
.section-head { flex-wrap: wrap; margin-bottom: 12px; }
h3 { display: flex; align-items: center; gap: 8px; margin: 0; color: var(--el-text-color-primary); font-size: 15px; line-height: 22px; }
h3::before { content: ''; width: 3px; height: 15px; border-radius: 2px; background: var(--el-color-primary); }
.note, .scope-count, .node-hint, .notice, .check-status { font-size: 13px; line-height: 1.55; color: var(--el-text-color-regular); }
.note, .node-actions, .footer-actions { margin-left: auto; }
.note, .node-hint, .notice { overflow-wrap: anywhere; }
.scope-count strong, .notice a { color: var(--el-color-primary); }
.node-actions .el-button { margin: 0; font-size: 13px; }
.task-fields, .explore-fields { display: grid; grid-template-columns: 1.15fr 1fr 1fr; gap: 12px 16px; }
.task-fields .el-form-item { min-width: 0; margin: 0; }
.task-fields :deep(.el-form-item__label) { margin: 0 0 6px; line-height: 20px; }
.task-fields :deep(.el-select__wrapper.is-disabled .el-select__selected-item) { color: var(--el-text-color-regular); }
.node-field { grid-column: span 2; }
.node-field.full-width { grid-column: 1 / -1; }
.notice, .el-alert { margin: 10px 0 0; }
.environment-help { display: grid; gap: 6px; }
.environment-help b { font-weight: 600; color: var(--el-text-color-primary); }
.module-list { max-height: 288px; overflow: auto; border: 1px solid var(--el-border-color-light); border-radius: 4px; }
.module-table { width: 100%; table-layout: fixed; border-spacing: 0; text-align: center; font-size: 13px; }
.module-table th, .module-table td { padding: 4px 12px; height: 32px; overflow-wrap: anywhere; }
.module-table th { position: sticky; top: 0; z-index: 2; color: var(--el-text-color-regular); background: var(--el-fill-color-light); }
.module-table th:not(:first-child) { width: 112px; }
.module-table th:first-child, .module-table td:first-child { text-align: left; }
.module-table td { border-top: 1px solid var(--el-border-color-lighter); }
.module-table tr:hover { background: var(--el-fill-color-lighter); }
.module-table .el-checkbox { max-width: 100%; vertical-align: middle; }
.module-table :deep(.el-checkbox__label) { min-width: 0; overflow: hidden; text-overflow: ellipsis; font-size: 13px; }
.module-table .empty { text-align: center; color: var(--el-text-color-secondary); padding: 14px; }
.module-table .exploration { background: var(--el-fill-color-lighter); padding: 12px; }
.explore-fields { grid-template-columns: 100px minmax(0, 1.4fr) minmax(0, 1fr); }
.explore-fields label { display: grid; gap: 6px; align-content: start; min-width: 0; }
.explore-fields .el-input-number { width: 100%; }
.spec-error { margin: 8px 0 0; font-size: 12px; line-height: 1.6; color: var(--el-color-danger); }
.preview-issues { max-height: 144px; overflow-y: auto; margin: 0 0 10px; padding: 8px 12px 8px 28px; background: var(--el-color-warning-light-9); }
.preview-issues, .warning { color: var(--el-color-warning-dark-2); }
.task-footer { justify-content: space-between; text-align: left; }
.check-status { gap: 6px; }
.check-status .el-icon { flex: none; font-size: 15px; }
.check-status.passed { color: var(--el-color-success-dark-2); }
.footer-actions { flex: none; }
@media (max-width: 700px) {
  :global(.automation-task-form > .el-dialog__body) { padding: 0 14px; }
  :global(.automation-task-form > .el-dialog__footer) { padding: 10px 14px; }
  .task-fields, .explore-fields { grid-template-columns: minmax(0, 1fr); }
  .node-field { grid-column: 1; }
  .note { flex: 1 0 100%; }
  .task-footer { flex-wrap: wrap; }
  .module-list { max-height: 336px; }
  .module-table th:not(:first-child) { width: 74px; }
  .module-table th:last-child { width: 92px; }
  .module-table th, .module-table td { padding-inline: 5px; }
  .node-actions { gap: 6px; }
  .node-actions .el-button { font-size: 12px; }
}
</style>

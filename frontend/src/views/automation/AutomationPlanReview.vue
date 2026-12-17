<template>
  <el-drawer :model-value="true" size="min(1320px, 100vw)" class="plan-review" :before-close="close"
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @closed="emit('close')">
    <template #header>
      <div>
        <div class="title-line">
          <h2>{{ plan.name }}</h2>
          <el-tag size="small" :type="planStates[plan.status].type">{{ planStates[plan.status].label }}</el-tag>
          <el-button v-if="plan.version" link :icon="Edit" :disabled="busy" @click="editScope">编辑计划</el-button>
        </div>
        <div class="meta">{{ plan.project_name }}　/　{{ plan.version_name }}　·　{{ plan.modules.length }} 个模块
          <span v-if="plan.status === 'approved'">　·　{{ plan.approved_by }} 已审核　R{{ plan.revision }}</span>
        </div>
      </div>
    </template>
    <div class="review-toolbar">
      <strong>{{ parsing ? '本次解析' : '解析进度' }}</strong>
      <el-progress :percentage="Math.round(100 * progress / (progressTotal || 1))" :show-text="false" />
      <span>{{ progress }} / {{ progressTotal }}</span>
      <span v-if="parsing" class="muted" role="status">
        {{ methodLabels[parsing.method] }} · {{ parsing.caseId ? '#' + parsing.caseId : parsing.scope }}
      </span>
      <div class="tools">
        <template v-if="parsing">
          <el-button v-if="parsing.method === 'ai' && parsing.total > 1" :disabled="stopping"
            @click="stopping = true">{{ stopping ? '本条完成后停止' : '停止解析' }}</el-button>
        </template>
        <template v-else>
          <el-dropdown v-for="method in ['ai', 'original']" :key="method" trigger="click"
            :disabled="busy || dirty || !plan.case_count" @command="parse(method, $event)">
            <el-button :icon="method === 'ai' ? MagicStick : Document" :disabled="busy || dirty || !plan.case_count">
              {{ methodLabels[method] }}<el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-for="scope in scopes" :key="scope.key" :command="scope.key"
                  :divided="scope.key === 'all' && scopes.length > 1">
                  {{ scope.label }}{{ scope.key === 'current' ? '' : '（' + scope.rows.length + ' 条）' }}
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-button v-if="plan.status === 'approved'" :icon="VideoPlay" type="primary" :disabled="busy || dirty"
            @click="emit('run', plan)">创建执行任务</el-button>
          <el-button v-else type="primary" :icon="Checked" :disabled="busy || dirty || plan.status !== 'review'"
            @click="approve">全部审核通过（{{ plan.case_count }}）</el-button>
        </template>
      </div>
    </div>
    <el-alert v-if="errorText" :title="errorText" type="error" show-icon :closable="false">
      <el-button link type="primary" :disabled="busy" @click="reload">刷新计划</el-button>
    </el-alert>
    <div class="review-layout">
      <aside>
        <AutomationCaseTree ref="caseTree" v-model:search="search" v-model:only-issues="onlyIssues"
          :rows="matches" :current="current" filter-label="仅看待处理" :issue-count="flagged.length" :disabled="saving" @select="select">
          <template #status="{ row }"><span :class="itemStatus(row).type">{{ itemStatus(row).label }}</span></template>
        </AutomationCaseTree>
      </aside>
      <main v-if="current" ref="content">
        <h3><span class="muted">#{{ current.id }}</span> {{ current.title }}</h3>
        <el-alert v-if="current.state === 'missing'" type="error" :title="current.issues[0]" show-icon :closable="false" />
        <template v-else>
          <div class="skills">
            <span>匹配的 skill</span>
            <el-tag v-for="skill in current.skills" :key="skill.id" effect="plain" size="small">
              {{ skillLabels[skill.kind]?.title }} · {{ skill.name }} R{{ skill.number }}
            </el-tag>
            <span v-if="!current.skills.some(skill => skill.kind === 'module')" class="danger">缺少已发布的模块skill</span>
          </div>
          <el-alert v-if="current.state === 'stale'" type="warning" title="用例或已发布的 skill 已变更，请重新解析后再审核。" show-icon :closable="false" />
          <div v-if="current.issues.length || current.risks.length" class="warnings">
            <p v-for="issue in current.issues" :key="issue" class="danger">需修改　{{ issue }}</p>
            <p v-for="risk in current.risks" :key="risk" class="warning">请核对　{{ risk }}</p>
          </div>
          <div class="columns">
            <section>
              <h4>原始用例</h4>
              <dl>
                <template v-if="current.device_name"><dt>测试设备</dt><dd>{{ current.device_name }}</dd></template>
                <template v-for="(label, key) in sourceLabels" :key="key">
                  <dt>{{ label }}</dt>
                  <dd>{{ current.source[key]?.replace(/<br\s*\/?>/gi, '\n') || '—' }}</dd>
                </template>
              </dl>
            </section>
            <section>
              <h4>执行步骤
                <MidsceneYaml v-if="current.midscene_yaml" :key="current.id" :item="current" :disabled="dirty || busy" />
                <span class="muted">{{ methodLabels[current.method] }}</span>
              </h4>
              <el-empty v-if="current.state !== 'ready'" :image-size="72" description="解析后可核对并编辑步骤" />
              <div v-else class="steps">
                <div class="mode">验证方式
                  <el-radio-group v-model="draft.verification" size="small" :disabled="busy || current.policy.verification !== 'auto'" @change="changeMode">
                    <el-radio-button value="final">最终验证</el-radio-button>
                    <el-radio-button value="step">逐步验证</el-radio-button>
                  </el-radio-group>
                </div>
                <p class="mode-note">{{ draft.verification === 'step'
                  ? '每步完成后立即核对对应预期。断言失败或无法确认时，停止当前用例。'
                  : '执行器 1.9 起，在结束时按步骤截图核对过程与最终状态，适合步骤和预期条数不同的用例。' }}</p>
                <label>测试数据</label>
                <el-input v-model="draft.test_data" type="textarea" :disabled="busy" :autosize="{ minRows: 1, maxRows: 6 }"
                  placeholder="按需补充输入值，仅用于本计划" aria-label="计划测试数据" />
                <div v-for="(step, index) in draft.steps" :key="index" class="step">
                  <div class="step-index">
                    第 {{ index + 1 }} 步
                    <div>
                      <el-button link :icon="Top" title="上移" aria-label="上移" :disabled="busy || !index" @click="move(index, -1)" />
                      <el-button link :icon="Bottom" title="下移" aria-label="下移" :disabled="busy || index === draft.steps.length - 1" @click="move(index, 1)" />
                      <el-button link type="danger" :icon="Delete" title="删除步骤" aria-label="删除步骤"
                        :disabled="busy || draft.steps.length === 1" @click="remove(index)" />
                    </div>
                  </div>
                  <el-input v-model="step.action" type="textarea" :disabled="busy" :autosize="{ minRows: 1, maxRows: 8 }"
                    placeholder="填写界面操作" :aria-label="`第 ${index + 1} 步操作`" />
                  <template v-if="draft.verification === 'step'">
                    <label>预期结果</label>
                    <el-input v-model="step.expected" type="textarea" :disabled="busy" :autosize="{ minRows: 1, maxRows: 8 }"
                      placeholder="填写该步骤的预期结果" :aria-label="`第 ${index + 1} 步预期`" />
                  </template>
                </div>
                <el-button link type="primary" :icon="Plus" :disabled="busy || draft.steps.length >= 12" @click="add">添加步骤</el-button>
                <template v-if="draft.verification === 'final'">
                  <label>最终预期结果</label>
                  <el-input v-model="draft.steps[draft.steps.length - 1].expected" type="textarea" :disabled="busy"
                    :autosize="{ minRows: 2, maxRows: 12 }" placeholder="填写最终预期结果" aria-label="最终预期结果" />
                </template>
              </div>
            </section>
          </div>
        </template>
      </main>
    </div>
    <template #footer>
      <div class="footer">
        <span v-if="dirty">当前用例有未保存的修改{{ plan.status === 'approved' ? '，保存后需重新审核' : '' }}</span>
        <span v-else-if="plan.status === 'approved'">{{ plan.case_count }} 条用例已审核，可重复创建执行任务</span>
        <span v-else>已选 {{ plan.case_count }} 条用例，{{ blocked.length }} 条需修改，{{ risks.length }} 条需核对</span>
        <el-button :disabled="busy" @click="close(() => emit('close'))">关闭</el-button>
        <el-button v-if="dirty" :disabled="busy" @click="resetDraft">撤销改动</el-button>
        <el-button v-if="current?.state === 'ready'" type="primary" :disabled="!dirty || busy" :loading="saving" @click="save">保存步骤</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ArrowDown, Bottom, Checked, Delete, Document, Edit, MagicStick, Plus, Top, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { approvePlan, getPlan, parsePlan, planError, savePlanCase } from '@/api/automationPlans'
import { planModuleName, planStates } from './planUi'
import AutomationCaseTree from './AutomationCaseTree.vue'
import { parseRows, parseScopes } from './planParsing'
import { skillLabels } from './skillLabels'
import MidsceneYaml from './MidsceneYaml.vue'

const props = defineProps({ initial: Object })
const emit = defineEmits(['close', 'edit', 'run'])
const plan = ref(props.initial)
const search = ref('')
const onlyIssues = ref(false)
const caseTree = ref(null)
const current = ref(null)
const content = ref(null)
const draft = ref(null)
const before = ref('')
const dirty = computed(() => !!draft.value && before.value !== JSON.stringify(draft.value))
const saving = ref(false)
const parsing = ref(null)
const stopping = ref(false)
const progress = computed(() => parsing.value?.done ?? plan.value.parsed_count)
const progressTotal = computed(() => parsing.value?.total ?? plan.value.case_count)
const busy = computed(() => saving.value || !!parsing.value)
const errorText = ref('')
const sourceLabels = { preconditions: '前置条件', steps: '测试步骤', test_data: '测试数据', expected: '预期结果' }
const methodLabels = { original: '按原文拆分', manual: '人工编辑', ai: 'AI 解析' }
const blocked = computed(() => plan.value.items.filter(row => row.issues.length))
const risks = computed(() => plan.value.items.filter(row => row.risks.length))
const flagged = computed(() => plan.value.status === 'approved' ? [] :
  plan.value.items.filter(row => row.issues.length || row.risks.length || row.state !== 'ready'))
const matches = computed(() => {
  const rows = onlyIssues.value ? flagged.value : plan.value.items
  const query = search.value.trim().toLowerCase()
  return query ? rows.filter(row =>
    `#${row.id} ${planModuleName(row)} ${row.title}`.toLowerCase().includes(query)) : rows
})
const scopes = computed(() => parseScopes(plan.value.items, current.value, matches.value))

function itemStatus(row) {
  if (row.state === 'missing') return { type: 'danger', label: '不可用' }
  if (row.state === 'stale') return { type: 'danger', label: '待更新' }
  if (row.state === 'pending') return { type: 'muted', label: '未解析' }
  if (row.issues.length) return { type: 'danger', label: '需修改' }
  if (plan.value.status === 'approved') return { type: 'success', label: '已审核' }
  if (row.risks.length) return { type: 'warning', label: '需核对' }
  return { type: 'success', label: '已解析' }
}
function resetDraft() {
  const row = current.value
  draft.value = row?.state === 'ready' ? {
    verification: row.verification, test_data: row.test_data, steps: row.steps.map(step => ({ ...step })),
  } : null
  before.value = JSON.stringify(draft.value)
}
function display(row) {
  current.value = row
  resetDraft()
  if (content.value) content.value.scrollTop = 0
}
function apply(planData) {
  plan.value = planData
  if (planData.status === 'approved') onlyIssues.value = false
  display(planData.items.find(row => row.id === current.value?.id) ?? planData.items[0])
}
apply(props.initial)

async function canLeave() {
  if (busy.value) return false
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前步骤尚未保存，放弃这些修改？', '未保存的修改',
      { confirmButtonText: '放弃修改', cancelButtonText: '继续编辑' })
    return true
  } catch { return false }
}
onBeforeRouteLeave(canLeave)
onBeforeUnmount(() => { stopping.value = true })
async function close(done) { if (await canLeave()) done() }
async function editScope() { if (await canLeave()) emit('edit', plan.value) }
async function select(row) {
  if (row.id === current.value?.id) return
  if (parsing.value || await canLeave()) display(row)
}
async function reload() {
  if (!await canLeave()) return
  saving.value = true
  try {
    apply(await getPlan(plan.value.id))
    errorText.value = ''
  } catch (error) {
    errorText.value = planError(error, '刷新计划失败')
  } finally { saving.value = false }
}

async function parse(method, scopeKey) {
  if (busy.value || dirty.value) return
  const scope = scopes.value.find(s => s.key === scopeKey)
  if (!scope?.rows.length) return
  const rows = [...scope.rows]
  const missing = rows.find(row => row.state === 'missing')
  if (missing) {
    search.value = ''
    onlyIssues.value = false
    display(missing)
    await nextTick()
    caseTree.value?.reveal()
    return ElMessage.warning(`用例 #${missing.id} 已不可用，请先从计划中移除或选择其他范围。`)
  }
  const ai = method === 'ai'
  const existing = rows.filter(row => row.state !== 'pending').length
  if (ai || existing) {
    const message = [
      `将解析${scope.label}，共 ${rows.length} 条。`,
      ai && '用例内容、测试数据和匹配的已发布 Skill 将发送至当前配置的 AI 模型，逐条解析并保存。',
      existing && `将覆盖其中 ${existing} 条用例在计划中保存的步骤、验证方式和测试数据，包括手动修改。原始用例保持不变。`,
      plan.value.status === 'approved' && '保存解析结果后，整份计划需要重新审核。',
    ].filter(Boolean).join('')
    try {
      await ElMessageBox.confirm(message, methodLabels[method], {
        confirmButtonText: existing ? '确认重新解析' : '开始解析', cancelButtonText: '取消',
        type: existing ? 'warning' : 'info',
      })
    } catch { return }
  }
  stopping.value = false
  errorText.value = ''
  parsing.value = { method, scope: scope.label, done: 0, total: rows.length, caseId: null }
  try {
    await parseRows(rows, method, plan.value.revision, async data => {
      parsing.value.caseId = data.cases.length === 1 ? data.cases[0] : null
      const result = await parsePlan(plan.value.id, data)
      parsing.value.done += data.cases.length
      if (plan.value.status === 'approved') plan.value.status = 'review'
      return result
    }, () => stopping.value)
    const { done, total } = parsing.value
    if (done < total) ElMessage.info(`已停止解析，已保存 ${done} / ${total} 条用例`)
    else ElMessage.success(`${methodLabels[method]}完成，已保存 ${done} 条用例`)
  } catch (error) {
    const { done, total, caseId } = parsing.value
    const target = caseId ? `#${caseId}` : scope.label
    errorText.value = `${target} 解析失败，本次已保存 ${done} / ${total} 条。` + planError(error, '请刷新后重试')
  } finally {
    try { apply(await getPlan(plan.value.id)) }
    catch (error) { errorText.value += planError(error, '刷新计划失败，请刷新后核对最新内容。') }
    parsing.value = null
  }
}

function changeMode(mode) {
  const steps = draft.value.steps
  if (mode === 'final') {
    const combined = steps.map(step => step.expected).filter(Boolean).join('\n')
    steps.forEach(step => { step.expected = '' })
    steps[steps.length - 1].expected = combined
  } else {
    const lines = steps.at(-1).expected.split(/\r\n?|\n|<br\s*\/?>/i).map(line => line.trim()).filter(Boolean)
    if (lines.length === steps.length) {
      steps.forEach((step, index) => { step.expected = lines[index] })
    } else {
      ElMessage.info('步骤与预期条数不同，已保留完整预期在最后一步。请按操作分配预期，或使用最终验证。')
    }
  }
}
function modifySteps(edit) {
  const steps = draft.value.steps
  const final = draft.value.verification === 'final'
  const text = steps[steps.length - 1].expected
  if (final) steps[steps.length - 1].expected = ''
  edit(steps)
  if (final) steps[steps.length - 1].expected = text
}
function add() { modifySteps(steps => steps.push({ action: '', expected: '' })) }
function remove(index) { modifySteps(steps => steps.splice(index, 1)) }
function move(index, offset) { modifySteps(steps => steps.splice(index + offset, 0, ...steps.splice(index, 1))) }
async function save() {
  if (draft.value.steps.length > 12) return ElMessage.warning('每条用例最多支持 12 步，请合并步骤。')
  if (draft.value.steps.some(step => !step.action.trim())) return ElMessage.warning('请填写每一步操作')
  if (draft.value.verification === 'step' && draft.value.steps.some(step => !step.expected.trim())) {
    return ElMessage.warning('请为每个步骤填写对应预期')
  }
  saving.value = true
  errorText.value = ''
  try {
    apply(await savePlanCase(plan.value.id, { ...draft.value, case: current.value.id, revision: plan.value.revision }))
    ElMessage.success('已保存到执行计划，原用例保持不变')
  } catch (error) {
    errorText.value = planError(error, '保存步骤失败')
  } finally { saving.value = false }
}
async function approve() {
  if (blocked.value.length) {
    onlyIssues.value = true
    search.value = ''
    display(blocked.value[0])
    await nextTick()
    caseTree.value?.reveal()
    return ElMessage.warning('请先处理标为“需修改”的用例')
  }
  const risk = risks.value.length ? `其中 ${risks.value.length} 条有风险提示，请确认已逐条核对。` : ''
  try {
    await ElMessageBox.confirm(`本次审核包含计划中的全部 ${plan.value.case_count} 条用例，不受当前筛选影响。确认已核对所有操作、数据和预期结果？${risk}`,
      '审核全部用例', { confirmButtonText: '确认全部通过', cancelButtonText: '返回核对', type: 'warning' })
  } catch { return }
  saving.value = true
  errorText.value = ''
  try {
    apply(await approvePlan(plan.value.id, { revision: plan.value.revision, confirm_risks: true }))
    ElMessage.success(`全部 ${plan.value.case_count} 条用例已审核通过，可以创建执行任务`)
  } catch (error) {
    errorText.value = planError(error, '审核失败')
  } finally { saving.value = false }
}
</script>

<style scoped>
:global(body:has(.plan-review) .chat-launcher) { visibility: hidden; }
:global(.plan-review .el-drawer__header) { padding: 18px 22px 14px; margin: 0; border-bottom: 1px solid var(--el-border-color-light); }
:global(.plan-review .el-drawer__body) { display: flex; flex-direction: column; padding: 0; }
:global(.plan-review .el-drawer__footer) { padding: 12px 20px; border-top: 1px solid var(--el-border-color-light); }
.title-line, .skills, .review-toolbar, .mode, .step-index, .footer { display: flex; align-items: center; gap: 10px; }
.title-line, .review-toolbar, .skills, .footer { flex-wrap: wrap; }
h2, h3, h4 { margin: 0; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
h2 { font-size: 18px; }
h3 { font-size: 16px; line-height: 1.5; }
h4 { font-size: 14px; background: var(--el-fill-color-light); padding: 10px 14px; }
h4 span { font-weight: normal; float: right; font-size: 12px; }
.meta, .muted, .footer span { color: var(--el-text-color-secondary); font-size: 13px; font-weight: normal; }
.meta { margin-top: 6px; }
.review-toolbar { padding: 12px 22px; font-size: 14px; border-bottom: 1px solid var(--el-border-color-light); }
.review-toolbar .el-progress { width: 108px; }
.tools { margin-left: auto; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.review-layout { display: grid; grid-template-columns: minmax(238px, 23%) 1fr; min-height: 0; flex: 1; font-size: 14px; }
aside { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid var(--el-border-color-light); }
.step-index, .mode { justify-content: space-between; }
main { min-width: 0; overflow: auto; min-height: 0; padding: 18px 22px; }
.skills { margin: 10px 0 14px; font-size: 13px; }
.warnings {
  font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; padding: 10px 14px;
  margin-bottom: 12px; border-radius: 4px; background: var(--el-color-warning-light-9);
}
.warnings p { margin: 0; }
.warning { color: #a55a07; }
.danger { color: var(--el-color-danger-dark-2); }
.success { color: var(--el-color-success-dark-2); }
.columns { display: grid; grid-template-columns: minmax(0, 4fr) minmax(0, 5fr); gap: 16px; margin-top: 14px; align-items: start; }
section { border: 1px solid var(--el-border-color-light); border-radius: 5px; overflow: hidden; }
dl, .steps { margin: 0; padding: 14px; }
dt, .steps > label, .step > label { color: var(--el-text-color-secondary); display: block; font-size: 13px; margin-bottom: 6px; }
dd { margin: 0 0 16px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.step { border-top: 1px solid var(--el-border-color-light); padding-top: 10px; margin-top: 14px; }
.step-index { margin-bottom: 6px; font-weight: 600; }
.steps label, .steps > .el-button { margin-top: 12px; }
.mode-note { margin: 8px 0; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.footer span { margin-right: auto; }
.footer .el-button { margin-left: 0; }
@media (max-width: 960px) { .columns { grid-template-columns: 100%; } }
@media (max-width: 650px) {
  .review-layout { display: block; overflow-y: auto; }
  main { padding: 12px; }
}
</style>

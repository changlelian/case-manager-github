<template>
  <section class="precheck">
    <p class="scope">{{ project.name }} · {{ library === 'dev_library' ? '用例执行' : '用例基线' }}　仅匹配已发布技能，不启动执行器。</p>
    <el-form label-position="top">
      <div class="filters">
        <el-form-item label="用例版本">
          <el-select v-model="versionId" aria-label="预检用例版本" placeholder="请选择用例版本" no-data-text="当前用例库暂无版本">
            <el-option v-for="version in versions" :key="version.id" :label="version.name" :value="version.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="模块">
          <el-select v-model="moduleName" aria-label="预检模块" :disabled="!cases.length" :loading="loadingCases"
            placeholder="请选择模块" @change="selectFirstCase">
            <el-option v-for="[name, count] in modules" :key="name" :value="name" :label="`${name || '未分模块'}（${count}）`" />
          </el-select>
        </el-form-item>
      </div>
      <el-form-item label="测试用例">
        <el-select-v2 v-model="caseId" filterable aria-label="预检测试用例" :options="options" :disabled="!options.length"
          placeholder="输入编号或标题筛选用例" no-match-text="未找到用例" />
      </el-form-item>
    </el-form>
    <el-alert v-if="!loadingCases && missingModule" type="warning" title="此版本已没有该技能关联的模块，请重新选择模块。" :closable="false" show-icon />
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon>
      <el-button type="primary" link @click="caseId ? loadSnapshot() : loadCases()">重试</el-button>
    </el-alert>
    <el-empty v-else-if="!loadingCases && !cases.length" :image-size="72" :description="versionId ? '当前版本暂无用例' : '请先选择用例版本'" />
    <div v-else v-loading="loadingCases || loadingSnapshot" class="preview">
      <template v-if="snapshot">
        <el-alert :type="snapshot.issues.length ? 'warning' : 'success'" :closable="false" show-icon
          :title="snapshot.issues.length ? '请先处理以下问题' : '技能匹配通过'">
          <div v-for="issue in snapshot.issues" :key="issue">{{ issue }}</div>
        </el-alert>
        <p v-if="library !== 'dev_library' || snapshot.execution_method !== 'automated'" class="hint">
          当前用例可预览技能。只有执行库中标为自动化的用例才能提交任务。
        </p>
        <h3>技能加载顺序</h3>
        <el-table :data="layers" border size="small">
          <el-table-column prop="layer" label="层级" width="146" />
          <el-table-column label="生效内容" min-width="178">
            <template #default="{ row }">
              <details v-if="row.body">
                <summary>{{ row.name }}</summary>
                <div class="skill-content">{{ row.body }}</div>
              </details>
              <span v-else>{{ row.name }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="revision" label="来源" width="96" />
        </el-table>
        <h3>执行约束</h3>
        <SkillRuleSummary :rules="snapshot.policy" />
        <p v-if="snapshot.policy.verification !== 'auto'" class="hint">提交任务时需要在线的 Midscene 桌面或 Android 执行器，每条用例最多 12 步。</p>
        <h3>用例步骤 <span>{{ snapshot.actions.length }} 步</span></h3>
        <dl>
          <div v-if="snapshot.device || snapshot.policy.require_device">
            <dt>测试设备</dt><dd>{{ snapshot.device || '提交任务时选择' }}</dd>
          </div>
          <div v-if="snapshot.preconditions"><dt>前置条件</dt><dd>{{ snapshot.preconditions }}</dd></div>
          <div v-if="snapshot.test_data"><dt>测试数据</dt><dd>{{ snapshot.test_data }}</dd></div>
        </dl>
        <el-table :data="stepRows" border size="small" empty-text="尚未填写步骤">
          <el-table-column type="index" label="#" width="44" align="center" />
          <el-table-column label="测试步骤" min-width="172">
            <template #default="{ row }">{{ row.action || '缺少步骤' }}</template>
          </el-table-column>
          <el-table-column v-if="snapshot.policy.verification === 'step'" label="对应预期" min-width="172">
            <template #default="{ row }">{{ row.expected || '缺少预期' }}</template>
          </el-table-column>
        </el-table>
        <template v-if="snapshot.policy.verification !== 'step'">
          <h3>预期结果</h3>
          <div class="expected">{{ snapshot.expected || '尚未填写预期结果' }}</div>
        </template>
      </template>
    </div>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { precheckApplicationSkill } from '@/api/applicationSkills'
import SkillRuleSummary from './SkillRuleSummary.vue'
import { skillLabels } from './skillLabels'

const props = defineProps({ project: Object, library: String, versionName: String, initialModule: String })
const versions = computed(() => props.project.versions.filter(v => v.category === props.library))
const versionId = ref(versions.value.find(v => v.name === props.versionName)?.id ?? versions.value[0]?.id)
const cases = ref([])
const moduleName = ref(null)
const caseId = ref(null)
const error = ref('')
const snapshot = ref(null)
const loadingCases = ref(false)
const loadingSnapshot = ref(false)
let versionRequest = 0
let caseRequest = 0
const modules = computed(() => {
  const grouped = new Map()
  for (const item of cases.value) grouped.set(item.module, (grouped.get(item.module) || 0) + 1)
  return [...grouped]
})
const options = computed(() => cases.value.filter(item => item.module === moduleName.value)
  .map(item => ({ value: item.id, label: `#${item.id}　${item.title}` })))
const missingModule = computed(() => props.initialModule && cases.value.length && moduleName.value === null)
const layers = computed(() => {
  const rows = []
  for (const kind of ['platform', 'overview', 'module']) {
    const layer = skillLabels[kind].title
    const matches = snapshot.value.skills.filter(skill => skill.kind === kind)
    if (!matches.length) rows.push({ layer, name: kind === 'module' ? '未匹配' : '未配置（可选）', revision: '—' })
    for (const skill of matches) rows.push({ layer, name: skill.name, body: skill.body, revision: `修订 ${skill.number}` })
  }
  return rows
})
const stepRows = computed(() => {
  const { actions, assertions } = snapshot.value
  return Array.from({ length: Math.max(actions.length, assertions.length) }, (_, i) =>
    ({ action: actions[i], expected: assertions[i] }))
})

function selectFirstCase() {
  const first = cases.value.find(c => c.module === moduleName.value && c.execution_method === 'automated')
  caseId.value = first?.id ?? options.value[0]?.value ?? null
}

async function loadCases() {
  const request = ++versionRequest
  caseId.value = moduleName.value = null
  cases.value = []
  error.value = ''
  if (!versionId.value) return
  loadingCases.value = true
  try {
    const result = await precheckApplicationSkill({ project: props.project.id, version: versionId.value })
    if (request !== versionRequest) return
    cases.value = result
    const preferred = props.initialModule ? result.find(c => c.module === props.initialModule)
      : result.find(c => c.execution_method === 'automated') ?? result[0]
    moduleName.value = preferred?.module ?? null
    selectFirstCase()
  } catch {
    if (request === versionRequest) error.value = '加载用例列表失败'
  } finally {
    if (request === versionRequest) loadingCases.value = false
  }
}

async function loadSnapshot() {
  const request = ++caseRequest
  snapshot.value = null
  error.value = ''
  loadingSnapshot.value = !!caseId.value
  if (!caseId.value) return
  try {
    const result = await precheckApplicationSkill({ project: props.project.id, version: versionId.value, case: caseId.value })
    if (request === caseRequest) snapshot.value = result
  } catch {
    if (request === caseRequest) error.value = '用例预检失败，请确认当前用例仍属于所选版本。'
  } finally {
    if (request === caseRequest) loadingSnapshot.value = false
  }
}

watch(caseId, loadSnapshot, { flush: 'sync' })
watch(versionId, loadCases, { immediate: true })
</script>

<style scoped>
.precheck { font-size: 13px; line-height: 1.6; }
.scope { margin: 0 0 14px; color: var(--el-text-color-regular); }
.filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr)); gap: 0 14px; }
.precheck :deep(.el-form-item) { margin-bottom: 14px; }
.preview { min-height: 180px; }
summary { color: var(--el-color-primary); cursor: pointer; }
.skill-content { max-height: 210px; overflow: auto; margin-block: 6px; white-space: pre-wrap; line-height: 1.65; }
.hint { margin: 8px 0; color: var(--el-text-color-regular); }
h3 { margin: 20px 0 8px; font-size: 14px; }
h3 span { margin-left: 5px; color: var(--el-text-color-secondary); font-weight: normal; font-size: 12px; }
dl { margin: 0; }
dl div { display: flex; margin-bottom: 9px; gap: 12px; }
dt { flex: 0 0 76px; color: var(--el-text-color-secondary); }
dd, .expected { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; }
</style>

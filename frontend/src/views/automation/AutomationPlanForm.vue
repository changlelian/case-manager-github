<template>
  <el-dialog :model-value="true" :title="initial.id ? '编辑执行计划' : '新建执行计划'" width="min(980px, 96vw)"
    align-center :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving" @close="emit('close')">
    <el-form label-position="top" :disabled="saving" @submit.prevent>
      <div class="plan-fields" :class="{ editing: initial.id }">
        <el-form-item label="计划名称" required>
          <el-input v-model="form.name" maxlength="120" placeholder="例如：新建工件库回归" clearable />
        </el-form-item>
        <el-form-item label="项目" required>
          <el-select v-model="form.project" filterable :disabled="!!initial.id" @change="changeProject">
            <el-option v-for="project in projects" :key="project.id" :value="project.id" :label="project.name" />
          </el-select>
        </el-form-item>
        <el-form-item label="用例版本" required>
          <el-select v-model="form.version" :disabled="!!initial.id" filterable placeholder="选择执行库版本"
            no-data-text="该项目暂无执行库版本" @change="loadOptions()">
            <el-option v-for="item in versions" :key="item.id" :value="item.id" :label="item.name" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!initial.id" label="用例失败处理策略">
          <el-select v-model="form.failure_strategy" aria-label="用例失败处理策略">
            <el-option v-for="(label, value) in failureStrategies" :key="value" :value="value" :label="label" />
          </el-select>
        </el-form-item>
      </div>
      <p v-if="!initial.id && form.failure_strategy === 'restart'" class="strategy-note">
        用例失败且还有下一条时，执行器会重启指定应用，包括任务开始前已打开的实例。请先保存工作。重启失败将中断任务。
      </p>
    </el-form>
    <el-alert v-if="errorText" :title="errorText" type="error" show-icon :closable="false">
      <el-button link type="primary" @click="loadOptions(!!rows.length)">重新加载用例</el-button>
    </el-alert>
    <el-alert v-if="unavailable" :title="`已移除 ${unavailable} 条不可用的用例，保存后生效。`" type="warning" :closable="false" />
    <div v-loading="loading" class="picker">
      <aside>
        <div class="heading">模块 <small>已选 / 总数</small></div>
        <div class="modules">
          <div v-for="row in groups" :key="row.name" class="module" :class="{ current: module === row.name }">
            <el-checkbox :aria-label="`选择模块 ${row.label}`" :model-value="row.count === row.ids.length"
              :indeterminate="row.count > 0 && row.count < row.ids.length" @change="toggle(row.ids, $event)" />
            <button type="button" :title="row.label" @click="module = row.name">
              <span>{{ row.label }}</span><small>{{ row.count }} / {{ row.ids.length }}</small>
            </button>
          </div>
          <p v-if="!groups.length" class="hint">暂无模块</p>
        </div>
      </aside>
      <section>
        <div class="heading">自动化用例
          <el-input v-model="search" :prefix-icon="Search" clearable placeholder="搜索当前模块的用例或 ID" />
        </div>
        <el-table :data="visible" row-key="id" size="small" height="min(39vh, 340px)"
          :empty-text="search ? '没有匹配的用例' : form.version ? '该版本暂无自动化用例' : '请选择用例版本'">
          <el-table-column width="43" align="center">
            <template #header>
              <el-checkbox aria-label="选择全部筛选结果" :model-value="!!filtered.length && selectedCount === filtered.length"
                :disabled="!filtered.length" :indeterminate="selectedCount > 0 && selectedCount < filtered.length"
                @change="toggle(filtered.map(item => item.id), $event)" />
            </template>
            <template #default="{ row }">
              <el-checkbox :aria-label="`选择用例 ${row.id}`" :model-value="checked.has(row.id)" @change="toggle([row.id], $event)" />
            </template>
          </el-table-column>
          <el-table-column prop="id" label="ID" width="76">
            <template #default="{ row }">
              <router-link class="case-id" :to="caseEditor(row.id)" title="编辑原用例" @click.stop>{{ row.id }}</router-link>
            </template>
          </el-table-column>
          <el-table-column prop="title" label="用例标题" min-width="180" show-overflow-tooltip />
          <el-table-column v-if="rows.some(row => row.test_device_id)" label="测试设备" width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.device_name || '—' }}</template>
          </el-table-column>
          <el-table-column label="操作" fixed="right" width="64" align="left">
            <template #default="{ row }">
              <router-link class="case-edit" :to="caseEditor(row.id)" title="编辑原用例" :aria-label="`编辑用例 ${row.id}`" @click.stop>
                <el-icon :size="15"><Edit /></el-icon>
              </router-link>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination v-if="filtered.length > pageSize" v-model:current-page="page" :page-size="pageSize" :total="filtered.length"
          layout="prev, pager, next" size="small" />
      </section>
    </div>
    <template #footer>
      <div class="footer">
        <span>已选 <b>{{ selectedModules }}</b> 个模块，<b>{{ checked.size }}</b> 条用例</span>
        <el-button :disabled="saving" @click="emit('close')">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!form.name.trim() || !checked.size || loading || !!errorText" @click="requestSave">
          {{ initial.id ? '保存计划' : '创建计划' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
  <el-dialog v-if="initial.id" v-model="strategyOpen" title="选择用例失败处理策略"
    width="min(440px, 94vw)" align-center append-to-body :close-on-click-modal="false"
    :close-on-press-escape="!saving" :show-close="!saving">
    <el-radio-group v-model="pendingStrategy" class="strategy-options" aria-label="用例失败处理策略" :disabled="saving">
      <el-radio v-for="(label, value) in failureStrategies" :key="value" :value="value" border>{{ label }}</el-radio>
    </el-radio-group>
    <p v-if="pendingStrategy === 'restart'" class="strategy-note">
      用例失败且还有下一条时，执行器会重启指定应用，包括任务开始前已打开的实例。请先保存工作。重启失败将中断任务。
    </p>
    <el-alert v-if="initial.status === 'approved'" type="warning" :closable="false" show-icon
      title="保存后需要重新审核，已提交的任务不受影响。" />
    <template #footer>
      <el-button :disabled="saving" @click="strategyOpen = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!failureStrategies[pendingStrategy]" @click="save">确认保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { Edit, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createPlan, updatePlan, getPlanOptions, planError } from '@/api/automationPlans'
import { executionVersions, failureStrategies } from './planUi'

const props = defineProps({ initial: Object, projects: Array })
const emit = defineEmits(['close', 'saved'])
const form = reactive({
  name: props.initial.name || '',
  project: props.initial.project || props.projects[0]?.id,
  version: props.initial.version,
  failure_strategy: props.initial.failure_strategy ?? 'continue',
})
const versions = computed(() => executionVersions(props.projects, form.project))
const rows = ref([])
const checked = ref(new Set())
const module = ref(null)
const search = ref('')
const pageSize = 10
const page = ref(1)
const loading = ref(false)
const saving = ref(false)
const errorText = ref('')
const unavailable = ref(0)
let request = 0
const groups = computed(() => {
  const byName = new Map()
  for (const row of rows.value) {
    if (!byName.has(row.module)) byName.set(row.module, [])
    byName.get(row.module).push(row.id)
  }
  return Array.from(byName, ([name, ids]) => ({
    name, ids, label: name || '未分模块', count: ids.filter(id => checked.value.has(id)).length,
  }))
})
const selectedModules = computed(() => groups.value.filter(row => row.count).length)
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return rows.value.filter(row => row.module === module.value && (`${row.id} ${row.title}`).toLowerCase().includes(query))
})
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const selectedCount = computed(() => filtered.value.filter(row => checked.value.has(row.id)).length)
watch(module, () => { search.value = ''; page.value = 1 })
watch(search, () => { page.value = 1 })
function caseEditor(id) {
  return { name: 'AutomationPlanCaseEdit', params: { id } }
}
function toggle(ids, on) {
  for (const id of ids) {
    if (on) checked.value.add(id)
    else checked.value.delete(id)
  }
}
function changeProject() {
  form.version = versions.value[0]?.id
  loadOptions()
}
async function loadOptions(preserve = false) {
  const key = ++request
  if (!preserve) {
    rows.value = []
    checked.value.clear()
    unavailable.value = 0
    search.value = ''
    page.value = 1
  }
  errorText.value = ''
  loading.value = !!form.version
  if (!form.version) return
  try {
    const result = await getPlanOptions({ project: form.project, version: form.version })
    if (key !== request) return
    rows.value = result
    const saved = preserve ? checked.value : new Set(props.initial.items?.map(row => row.id))
    checked.value = new Set(result.filter(row => saved.has(row.id)).map(row => row.id))
    unavailable.value += saved.size - checked.value.size
    if (!preserve || !result.some(row => row.module === module.value)) {
      module.value = result.find(row => checked.value.has(row.id))?.module ?? result.find(row => row.module)?.module ?? result[0]?.module
    }
    page.value = Math.min(page.value, Math.max(1, Math.ceil(filtered.value.length / pageSize)))
  } catch (error) {
    if (key === request) errorText.value = planError(error, '加载用例失败')
  } finally {
    if (key === request) loading.value = false
  }
}
defineExpose({ refreshCases: () => loadOptions(true) })
const strategyOpen = ref(false)
const pendingStrategy = ref('')
function requestSave() {
  if (!props.initial.id) return save()
  pendingStrategy.value = form.failure_strategy
  strategyOpen.value = true
}

async function save() {
  if (saving.value) return
  const selected = rows.value.filter(item => checked.value.has(item.id))
  saving.value = true
  try {
    const data = { ...form, name: form.name.trim(), cases: selected.map(item => item.id) }
    const result = props.initial.id
      ? await updatePlan(props.initial.id, { ...data, failure_strategy: pendingStrategy.value, revision: props.initial.revision })
      : await createPlan(data)
    emit('saved', result)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(planError(error, '保存执行计划失败'))
  } finally {
    saving.value = false
  }
}
onMounted(() => {
  if (!form.version) form.version = versions.value[0]?.id
  loadOptions()
})
</script>

<style scoped>
.plan-fields { display: grid; grid-template-columns: 1.2fr 1fr 1fr 172px; gap: 0 14px; }
@media (min-width: 841px) {
  .plan-fields.editing { grid-template-columns: 1.2fr 1fr 1fr; }
}
.strategy-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; }
.strategy-options :deep(.el-radio.is-bordered) { margin: 0; height: 42px; }
.strategy-options + .strategy-note, .strategy-options + .el-alert { margin-top: 14px; }
.strategy-note { margin: -6px 0 14px; line-height: 1.6; color: var(--el-text-color-regular); font-size: 13px; }
@media (max-width: 840px) {
  .plan-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.picker { border: 1px solid var(--el-border-color-light); display: grid; grid-template-columns: 26% 74%; border-radius: 5px; overflow: hidden; }
aside { border-right: 1px solid var(--el-border-color-light); }
.heading, .module, .module button, .footer { display: flex; align-items: center; }
.heading { min-height: 50px; justify-content: space-between; font-weight: 600; padding: 0 14px; border-bottom: 1px solid var(--el-border-color-light); }
.heading .el-input { width: min(245px, 65%); }
.case-id, .case-edit { color: var(--el-color-primary); text-decoration: none; }
.case-id:hover { text-decoration: underline; }
.case-edit { display: inline-flex; align-items: center; justify-content: center; vertical-align: middle; width: 26px; height: 26px; border-radius: 4px; }
.case-edit:hover { background: var(--el-color-primary-light-9); }
.modules { max-height: min(39vh, 340px); overflow: auto; padding: 5px 0; }
.module { padding: 0 14px; gap: 9px; color: var(--el-text-color-regular); }
.module.current { background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.module button { min-width: 0; flex: 1; justify-content: space-between; border: 0; background: none; cursor: pointer; padding: 0; height: 40px; color: inherit; font: inherit; }
.module button span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
small, .hint { font-size: 12px; font-weight: 400; white-space: nowrap; color: var(--el-text-color-secondary); }
.hint { text-align: center; }
.el-pagination { justify-content: flex-end; margin: 6px 12px; }
.footer span { margin-right: auto; color: var(--el-text-color-regular); }
b { color: var(--el-color-primary); }
.el-alert { margin-bottom: 10px; }
@media (max-width: 700px) {
  .plan-fields, .picker { grid-template-columns: 100%; }
  .modules { max-height: 130px; }
  .picker { overflow: auto; max-height: 45vh; }
}
</style>

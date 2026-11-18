<template>
  <div class="custom-assignment">
    <div class="filters">
      <label class="filter-item filter-search">
        <span>标题 / ID</span>
        <el-input v-model="filters.title" placeholder="搜索标题或 ID" clearable @keyup.enter="applyFilters" />
      </label>
      <label class="filter-item">
        <span>模块</span>
        <el-select v-model="filters.module" placeholder="全部模块" clearable filterable @change="applyFilters">
          <el-option
            v-for="module in moduleOptions"
            :key="module.value"
            :label="module.label"
            :value="module.value"
          />
        </el-select>
      </label>
      <label class="filter-item">
        <span>优先级</span>
        <el-select v-model="filters.priority" placeholder="全部优先级" clearable @change="applyFilters">
          <el-option v-for="priority in ['P0', 'P1', 'P2', 'P3']" :key="priority" :label="priority" :value="priority" />
        </el-select>
      </label>
      <label class="filter-item">
        <span>当前负责人</span>
        <el-select v-model="filters.assignee" placeholder="全部" clearable filterable @change="applyFilters">
          <el-option label="未分配" value="unassigned" />
          <el-option v-for="user in members" :key="user.id" :label="user.username" :value="String(user.id)" />
        </el-select>
      </label>
      <el-button @click="applyFilters">查询</el-button>
      <el-button @click="resetFilters">重置筛选</el-button>
    </div>

    <el-table :data="caseRows" v-loading="loading" row-key="id" border stripe class="case-table">
      <el-table-column width="54" align="center">
        <template #header>
          <el-checkbox
            :model-value="allCurrentSelected"
            :indeterminate="someCurrentSelected && !allCurrentSelected"
            :disabled="caseRows.length === 0"
            aria-label="选择当前页"
            @change="togglePage"
          />
        </template>
        <template #default="{ row }">
          <el-checkbox :model-value="selectedCases.has(row.id)" :aria-label="`选择用例 ${row.id}`" @change="checked => toggleCase(row, checked)" />
        </template>
      </el-table-column>
      <el-table-column prop="id" label="ID" width="90" />
      <el-table-column prop="title" label="标题" min-width="250" show-overflow-tooltip>
        <template #default="{ row }">
          <el-button type="primary" link @click="emit('open-case', row.id)">{{ row.title }}</el-button>
        </template>
      </el-table-column>
      <el-table-column prop="module" label="模块" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ row.module || '未分类' }}</template>
      </el-table-column>
      <el-table-column prop="priority" label="优先级" width="90" align="center">
        <template #default="{ row }"><el-tag size="small" effect="plain">{{ row.priority }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="130" align="center">
        <template #default="{ row }"><el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="assigned_to_name" label="当前负责人" width="130">
        <template #default="{ row }">{{ row.assigned_to_name || '—' }}</template>
      </el-table-column>
    </el-table>

    <div class="list-footer">
      <el-checkbox v-model="includeExecuted" @change="onIncludeChange">包含已有执行结果的用例</el-checkbox>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50, 100]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        @current-change="fetchCases"
        @size-change="onPageSizeChange"
      />
    </div>

    <div class="selection-box">
      <div class="selection-header">
        <strong>已选择 {{ selectedList.length }} 条用例</strong>
        <el-button type="primary" link :disabled="selectedList.length === 0" @click="clearSelection">清空选择</el-button>
      </div>
      <div v-if="selectedList.length" class="selected-items">
        <el-tag v-for="row in selectedList.slice(0, 20)" :key="row.id" closable effect="plain" @close="toggleCase(row, false)">
          #{{ row.id }} · {{ row.module || '未分类' }}
        </el-tag>
        <span v-if="selectedList.length > 20" class="muted">另有 {{ selectedList.length - 20 }} 条已选</span>
      </div>
      <div class="assignment-fields">
        <div class="assignment-field">
          <span>分配方式</span>
          <el-radio-group v-model="assignmentMode">
            <el-radio-button value="single">指定成员</el-radio-button>
            <el-radio-button value="average">平均分配</el-radio-button>
          </el-radio-group>
        </div>
        <div class="assignment-field assign-member-field">
          <span>分配给{{ assignmentMode === 'average' ? '（可多选）' : '' }}</span>
          <el-select v-if="assignmentMode === 'single'" v-model="assigneeId" placeholder="请选择项目成员" filterable clearable>
            <el-option v-for="user in members" :key="user.id" :label="user.username" :value="user.id" />
          </el-select>
          <el-select v-else v-model="assigneeIds" multiple filterable clearable collapse-tags collapse-tags-tooltip :max-collapse-tags="2" placeholder="请选择项目成员">
            <el-option v-for="user in members" :key="user.id" :label="user.username" :value="user.id" />
          </el-select>
        </div>
        <div v-if="assignmentMode === 'average' && selectedList.length && selectedAssignees.length" class="allocation-summary" :class="{ 'allocation-warning': selectedAssignees.length > selectedList.length }">
          <template v-if="selectedAssignees.length > selectedList.length">成员数不能超过所选用例数</template>
          <template v-else>
            <span v-for="(user, index) in selectedAssignees" :key="user.id" class="allocation-person">{{ user.username }} {{ plannedCounts[index] }} 条</span>
          </template>
        </div>
        <el-button class="preview-button" type="primary" :disabled="!canPreview" :loading="previewLoading" @click="openPreview">
          预览分配
        </el-button>
      </div>
    </div>

    <el-dialog v-model="previewVisible" :title="preview?.mode === 'average' ? '确认平均分配' : '确认自定义分配'" :width="preview?.mode === 'average' ? '720px' : '560px'" :close-on-click-modal="false">
      <template v-if="preview">
        <div class="preview-row"><span>当前项目 / 版本</span><strong>{{ projectName }} · {{ versionName }}</strong></div>
        <div v-if="preview.mode === 'single'" class="preview-row"><span>接收成员</span><strong>{{ preview.assignee_name }}</strong></div>
        <div v-else class="preview-row"><span>接收成员</span><strong>{{ preview.distribution.length }} 位，按成员列表顺序轮流分配</strong></div>
        <div class="preview-row"><span>选择用例</span><strong>{{ preview.total }} 条，跨 {{ preview.module_count }} 个模块</strong></div>
        <div class="preview-row"><span>新分配 / 更换负责人 / 已是该成员</span><strong>{{ preview.new_count }} / {{ preview.reassigned_count }} / {{ preview.same_assignee_count }}</strong></div>
        <el-table v-if="preview.mode === 'average'" :data="preview.distribution" border class="distribution-table">
          <el-table-column prop="assignee_name" label="成员" min-width="130" />
          <el-table-column prop="count" label="分配数量" width="100" align="center" />
          <el-table-column label="用例 ID" min-width="260">
            <template #default="{ row }"><span class="preview-case-ids">{{ row.case_ids.map(id => `#${id}`).join('、') }}</span></template>
          </el-table-column>
        </el-table>
        <el-alert
          v-if="preview.executed_count"
          :title="`其中 ${preview.executed_count} 条已有执行结果。确认后，这些用例将重置为 PEND。`"
          type="warning"
          :closable="false"
          show-icon
          class="reset-warning"
        />
        <el-checkbox v-if="preview.executed_count" v-model="resetConfirmed">
          我确认重置这 {{ preview.executed_count }} 条用例的执行结果
        </el-checkbox>
        <el-alert v-else title="本次选择的用例均为待执行，不会覆盖已有执行结果。" type="info" :closable="false" class="reset-warning" />
      </template>
      <template #footer>
        <el-button @click="previewVisible = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!preview || (preview.executed_count > 0 && !resetConfirmed)"
          :loading="submitLoading"
          @click="confirmAssignment"
        >{{ preview?.mode === 'average' ? '确认平均分配' : '确认分配' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getProject } from '@/api/projects'
import { getModules } from '@/api/testcases'
import { getCustomAssignmentCases, previewCustomAssignment, confirmCustomAssignment } from '@/api/customAssignments'
import { averageCounts, buildAveragePreviewPayload, buildPreviewPayload, excludeExecuted, selectPage } from './customAssignmentSelection'

const props = defineProps({
  projectId: { type: [String, Number], required: true },
  versionId: { type: [String, Number], required: true },
  active: { type: Boolean, default: false },
})
const emit = defineEmits(['assigned', 'open-case'])

const filters = reactive({ title: '', module: '', priority: '', assignee: '' })
const includeExecuted = ref(false)
const caseRows = ref([])
const modules = ref([])
const members = ref([])
const projectName = ref('')
const versionName = ref('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(false)
const selectedCases = ref(new Map())
const assigneeId = ref(null)
const assigneeIds = ref([])
const assignmentMode = ref('single')
const preview = ref(null)
const previewVisible = ref(false)
const previewLoading = ref(false)
const submitLoading = ref(false)
const resetConfirmed = ref(false)
let requestId = 0
let previewRequestId = 0
let optionsRequestId = 0

const moduleOptions = computed(() => modules.value.map(module => ({
  value: module || '__uncategorized', label: module || '未分类',
})))
const selectedList = computed(() => [...selectedCases.value.values()])
const selectedAssignees = computed(() => members.value.filter(user => assigneeIds.value.some(id => String(id) === String(user.id))))
const plannedCounts = computed(() => averageCounts(selectedList.value.length, selectedAssignees.value.length))
const canPreview = computed(() => selectedList.value.length > 0 && (
  assignmentMode.value === 'single'
    ? Boolean(assigneeId.value)
    : selectedAssignees.value.length > 0 && selectedAssignees.value.length <= selectedList.value.length
))
const allCurrentSelected = computed(() => caseRows.value.length > 0 && caseRows.value.every(row => selectedCases.value.has(row.id)))
const someCurrentSelected = computed(() => caseRows.value.some(row => selectedCases.value.has(row.id)))

const statusLabel = status => ({ pending: 'PEND-待执行', pass: 'PASS-通过', fail: 'FAIL-失败', na: 'N/A-待确定' })[status] || status
const statusType = status => ({ pending: 'info', pass: 'success', fail: 'danger', na: 'warning' })[status] || 'info'

const loadOptions = async () => {
  if (!props.projectId || !props.versionId) return
  const currentRequest = ++optionsRequestId
  try {
    const [project, moduleNames] = await Promise.all([
      getProject(props.projectId),
      getModules({ project: props.projectId, version: props.versionId }),
    ])
    if (currentRequest !== optionsRequestId) return
    projectName.value = project.name
    versionName.value = project.versions?.find(version => String(version.id) === String(props.versionId))?.name || ''
    const options = [...(project.members_info || [])]
    if (project.owner && !options.some(user => String(user.id) === String(project.owner))) {
      options.unshift({ id: project.owner, username: project.owner_username })
    }
    members.value = options
    modules.value = moduleNames || []
  } catch (error) {
    if (currentRequest === optionsRequestId) ElMessage.error('加载项目成员或模块失败')
  }
}

const fetchCases = async () => {
  if (!props.active || !props.projectId || !props.versionId) return
  const currentRequest = ++requestId
  loading.value = true
  try {
    const response = await getCustomAssignmentCases({
      project_id: props.projectId,
      version_id: props.versionId,
      title: filters.title.trim() || undefined,
      module: filters.module || undefined,
      priority: filters.priority || undefined,
      assignee: filters.assignee || undefined,
      include_executed: includeExecuted.value,
      page: page.value,
      page_size: pageSize.value,
    })
    if (currentRequest !== requestId) return
    caseRows.value = response.results || []
    total.value = response.count || 0
  } catch (error) {
    if (currentRequest !== requestId) return
    if (error.response?.status === 404 && page.value > 1) {
      page.value = 1
      await fetchCases()
    } else {
      ElMessage.error('加载可分配用例失败')
    }
  } finally {
    if (currentRequest === requestId) loading.value = false
  }
}

defineExpose({ refresh: fetchCases })

const applyFilters = () => { page.value = 1; fetchCases() }
const resetFilters = () => {
  filters.title = ''
  filters.module = ''
  filters.priority = ''
  filters.assignee = ''
  applyFilters()
}
const onPageSizeChange = () => { page.value = 1; fetchCases() }
const toggleCase = (row, checked) => { selectedCases.value = selectPage(selectedCases.value, [row], checked) }
const togglePage = checked => { selectedCases.value = selectPage(selectedCases.value, caseRows.value, checked) }
const clearSelection = () => { selectedCases.value = new Map() }
const onIncludeChange = enabled => {
  if (!enabled) {
    const remaining = excludeExecuted(selectedCases.value)
    const removed = selectedCases.value.size - remaining.size
    selectedCases.value = remaining
    if (removed) ElMessage.info(`已从选择中移除 ${removed} 条有执行结果的用例`)
  }
  page.value = 1
  fetchCases()
}

const openPreview = async () => {
  if (!canPreview.value) return
  const currentRequest = ++previewRequestId
  previewLoading.value = true
  try {
    const common = {
      projectId: props.projectId,
      versionId: props.versionId,
      selected: selectedCases.value,
      includeExecuted: includeExecuted.value,
    }
    const payload = assignmentMode.value === 'average'
      ? buildAveragePreviewPayload({ ...common, userIds: selectedAssignees.value.map(user => user.id) })
      : buildPreviewPayload({ ...common, userId: assigneeId.value })
    const response = await previewCustomAssignment(payload)
    if (currentRequest !== previewRequestId) return
    preview.value = response
    resetConfirmed.value = false
    previewVisible.value = true
  } catch (error) {
    if (currentRequest !== previewRequestId) return
    if (error.response?.status === 409) {
      clearSelection()
      fetchCases()
      ElMessage.warning('所选用例状态已变化，请刷新后重新选择')
    } else {
      ElMessage.error(error.response?.data?.detail || '预览分配失败')
    }
  } finally {
    if (currentRequest === previewRequestId) previewLoading.value = false
  }
}

const confirmAssignment = async () => {
  if (!preview.value || (preview.value.executed_count > 0 && !resetConfirmed.value)) return
  submitLoading.value = true
  try {
    const response = await confirmCustomAssignment({
      preview_token: preview.value.preview_token,
      reset_executed: resetConfirmed.value,
    })
    previewVisible.value = false
    preview.value = null
    clearSelection()
    assigneeId.value = null
    assigneeIds.value = []
    await fetchCases()
    emit('assigned')
    ElMessage.success(response.message || '分配成功')
  } catch (error) {
    if (error.response?.status === 409) {
      previewVisible.value = false
      preview.value = null
      clearSelection()
      fetchCases()
      ElMessage.warning('用例状态或负责人已变化，请重新选择并预览')
    } else {
      ElMessage.error(error.response?.data?.detail || '分配失败')
    }
  } finally {
    submitLoading.value = false
  }
}

watch([selectedCases, assigneeId, assigneeIds, assignmentMode, includeExecuted], () => {
  previewRequestId += 1
  previewLoading.value = false
  previewVisible.value = false
  preview.value = null
  resetConfirmed.value = false
}, { flush: 'sync' })

watch([() => props.projectId, () => props.versionId], () => {
  requestId += 1
  previewRequestId += 1
  optionsRequestId += 1
  caseRows.value = []
  total.value = 0
  previewVisible.value = false
  preview.value = null
  previewLoading.value = false
  resetConfirmed.value = false
  clearSelection()
  assigneeId.value = null
  assigneeIds.value = []
  assignmentMode.value = 'single'
  includeExecuted.value = false
  resetFilters()
  loadOptions()
}, { immediate: true })
watch(() => props.active, active => { if (active) fetchCases() })
</script>

<style scoped>
.filters { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; margin-bottom: 16px; }
.filter-item { display: flex; flex: 0 1 160px; flex-direction: column; gap: 6px; min-width: 128px; color: #606266; font-size: 13px; }
.filter-item .el-select { width: 100%; }
.filter-search { flex-basis: 205px; min-width: 185px; }
.case-table { width: 100%; }
.list-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin: 16px 0 20px; }
.selection-box { border: 1px solid #dce6f1; border-radius: 4px; background: #fcfdff; }
.selection-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 18px; border-bottom: 1px solid #edf0f4; }
.selected-items { display: flex; flex-wrap: wrap; gap: 7px; padding: 14px 18px 0; }
.muted { color: #909399; }
.assignment-fields { display: grid; grid-template-columns: minmax(220px, 270px) minmax(230px, 290px) minmax(160px, 1fr) auto; align-items: end; gap: 18px; padding: 17px 18px 18px; }
.assignment-field { display: flex; flex-direction: column; gap: 7px; min-width: 0; color: #606266; font-size: 13px; }
.assignment-field .el-radio-group, .assignment-field .el-select { width: 100%; }
.assignment-field :deep(.el-radio-button) { flex: 1; }
.assignment-field :deep(.el-radio-button__inner) { width: 100%; }
.allocation-summary { grid-column: 3; grid-row: 1; display: flex; align-items: center; flex-wrap: wrap; gap: 6px; min-height: 32px; color: #606266; font-size: 13px; }
.allocation-person { padding: 4px 7px; border: 1px solid #e4e7ed; border-radius: 3px; background: #fff; white-space: nowrap; }
.allocation-warning { color: #b88230; }
.preview-button { grid-column: 4; grid-row: 1; justify-self: end; min-width: 100px; }
.preview-row { display: flex; justify-content: space-between; gap: 14px; padding: 9px 0; border-bottom: 1px solid #ebeef5; }
.preview-row strong { text-align: right; font-weight: 600; }
.distribution-table { margin-top: 16px; }
.preview-case-ids { white-space: normal; word-break: break-word; line-height: 1.6; }
.reset-warning { margin: 18px 0 12px; }
@media (max-width: 1100px) { .assignment-fields { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; } .allocation-summary { grid-column: 1 / 4; grid-row: 2; } .preview-button { grid-column: 3; justify-self: end; } }
@media (max-width: 700px) { .filter-item, .filter-search { flex: 1 1 42%; } .list-footer { align-items: flex-start; } .assignment-fields { grid-template-columns: 1fr; } .allocation-summary, .preview-button { grid-column: 1; grid-row: auto; } .preview-button { width: 100%; } }
</style>

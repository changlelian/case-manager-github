<template>
  <el-dialog v-model="visible" title="用例详情" append-to-body align-center width="min(740px, 94vw)"
    @closed="emit('closed')">
    <template #header="{ titleId }">
      <div class="preview-header">
        <h2 :id="titleId">用例详情</h2>
        <span>本次执行快照</span>
      </div>
    </template>
    <div v-loading="loading" class="preview-body">
      <h3><span>#{{ row.id }}</span> {{ row.title }}</h3>
      <div class="metadata">
        <span v-if="row.module">{{ row.module }}</span>
        <span v-if="detail?.test_item">{{ detail.test_item }}</span>
        <span v-if="verificationLabels[row.verification]">{{ verificationLabels[row.verification] }}</span>
      </div>
      <div v-if="error" class="load-error" role="alert">
        {{ error }}
        <el-button link type="primary" @click="load">重新加载</el-button>
      </div>
      <template v-if="detail">
        <dl>
          <dt>前置条件</dt>
          <dd>{{ formatTestCaseText(detail.preconditions) || '—' }}</dd>
          <dt>测试数据</dt>
          <dd>{{ formatTestCaseText(detail.test_data) || '—' }}</dd>
        </dl>
        <table v-if="pairedSteps">
          <thead><tr><th scope="col">测试步骤</th><th scope="col">预期结果</th></tr></thead>
          <tbody>
            <tr v-for="(action, i) in detail.actions" :key="i">
              <td>{{ formatTestCaseText(action) }}</td>
              <td>{{ formatTestCaseText(detail.assertions[i]) }}</td>
            </tr>
          </tbody>
        </table>
        <dl v-else>
          <dt>测试步骤</dt>
          <dd>{{ formatTestCaseText(detail.steps || detail.actions?.join('\n')) || '—' }}</dd>
          <dt>预期结果</dt>
          <dd>{{ formatTestCaseText(detail.expected) || '—' }}</dd>
        </dl>
      </template>
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getExecutionCase } from '@/api/automationTasks'
import { formatTestCaseText } from '@/composables/formatTestCaseText'
import { verificationLabels } from './skillRules'

const props = defineProps({ taskId: { type: Number, required: true }, row: { type: Object, required: true } })
const emit = defineEmits(['closed'])
const visible = ref(true)
const detail = ref(null)
const loading = ref(false)
const error = ref('')
const controller = new AbortController()
const pairedSteps = computed(() => detail.value?.actions?.length &&
  detail.value.actions.length === detail.value.assertions?.length)

async function load() {
  loading.value = true
  error.value = ''
  try {
    detail.value = await getExecutionCase(props.taskId, props.row.id, controller.signal)
  } catch (err) {
    if (!controller.signal.aborted) {
      error.value = err.response?.status === 404 ? '本次执行的用例详情不存在或无权访问。' : '加载用例详情失败。'
    }
  } finally {
    loading.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => controller.abort())
</script>

<style scoped>
.preview-header, .metadata { display: flex; align-items: center; gap: 8px 14px; color: var(--el-text-color-secondary); font-size: 13px; }
h2, h3 { margin: 0; font-weight: 600; color: var(--el-text-color-primary); line-height: 1.5; }
h2 { font-size: 17px; }
h3 { font-size: 16px; }
h3 span { font-size: 14px; font-weight: 500; margin-right: 4px; color: var(--el-color-primary); }
.preview-body { min-height: 140px; max-height: 65vh; overflow: auto; overflow-wrap: anywhere; line-height: 1.7; }
.metadata { flex-wrap: wrap; margin: 4px 0 16px; }
.load-error { margin-top: 24px; }
dl { display: grid; grid-template-columns: 5em minmax(0, 1fr); gap: 12px; margin: 0; }
dl + dl { margin-top: 12px; }
dt { color: var(--el-text-color-secondary); }
dd { margin: 0; }
dd, td { white-space: pre-wrap; }
table { margin-top: 18px; width: 100%; table-layout: fixed; border-spacing: 0; text-align: left; }
td, th { padding: 9px 12px; vertical-align: top; border-bottom: 1px solid var(--el-border-color-lighter); }
th { position: sticky; top: 0; background: var(--el-fill-color-light); font-weight: 500; }
@media (max-width: 520px) {
  dl { display: block; }
  dt { margin: 12px 0 3px; font-size: 13px; }
  td, th { padding: 8px 6px; }
}
</style>

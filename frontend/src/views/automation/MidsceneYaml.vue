<template>
  <el-button link type="primary" :icon="Document" :loading="loading" :disabled="disabled" @click="open"
    :title="disabled ? '请保存步骤后查看 YAML' : '查看、复制或下载 Midscene YAML'">
    {{ taskId ? '执行 YAML' : '预览 YAML' }}
  </el-button>
  <el-dialog v-model="visible" append-to-body destroy-on-close width="min(820px, 95vw)" top="7vh"
    :title="'Midscene YAML · #' + item.id">
    <div class="script-meta">
      <strong>{{ item.title }}</strong>
      <el-radio-group v-if="item.android_yaml" v-model="android" size="small">
        <el-radio-button :value="false">Windows</el-radio-button>
        <el-radio-button :value="true">Android</el-radio-button>
      </el-radio-group>
      <el-tag v-else effect="plain">{{ native ? 'Midscene Test' : script.startsWith('android:') ? 'Android' : 'Windows' }}</el-tag>
    </div>
    <p class="script-note">{{ taskId ? '本次任务保存的脚本。' : '按当前已保存的步骤生成。' }}{{ native ? '执行节点注入 Skill 和测试数据，Midscene Test 依次执行前置条件和用例步骤。' : '历史脚本使用 tasks/flow 格式。' }}</p>
    <pre ref="code" tabindex="0" class="script-code"><code>{{ script }}</code></pre>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button :icon="Download" @click="download">下载 YAML</el-button>
      <el-button type="primary" :icon="CopyDocument" @click="copy">复制 YAML</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { CopyDocument, Document, Download } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getCaseYaml } from '@/api/automationTasks'

const props = defineProps({ item: { type: Object, required: true }, taskId: Number, disabled: Boolean })
const visible = ref(false)
const loading = ref(false)
const android = ref(false)
const snapshot = ref('')
const code = ref(null)
const script = computed(() => props.taskId ? snapshot.value :
  (android.value ? props.item.android_yaml : props.item.midscene_yaml) || '')
const native = computed(() => /^(beforeEach|cases):/.test(script.value))

async function open() {
  if (loading.value || props.disabled) return
  loading.value = true
  try {
    if (props.taskId) snapshot.value = (await getCaseYaml(props.taskId, props.item.id)).yaml
    if (!script.value) throw new Error()
    visible.value = true
  } catch {
    ElMessage.error('无法加载本次执行的 YAML，请刷新后重试。')
  } finally {
    loading.value = false
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(script.value)
    ElMessage.success('已复制 YAML')
  } catch {
    window.getSelection()?.selectAllChildren(code.value)
    ElMessage.info('已选中脚本，请按 Ctrl+C 复制')
  }
}
function download() {
  const url = URL.createObjectURL(new Blob([script.value], { type: 'application/yaml;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = (props.taskId ? 'task-' + props.taskId + '-' : '') + 'case-' + props.item.id +
    (native.value ? '-midscene-test' : script.value.startsWith('android:') ? '-android' : '-windows') + '.yaml'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<style scoped>
.script-meta { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.script-meta strong { overflow-wrap: anywhere; }
.script-note { font-size: 13px; color: var(--el-text-color-secondary); line-height: 1.65; margin: 8px 0 12px; }
.script-code { max-height: 53vh; overflow: auto; padding: 14px 16px; margin: 0; white-space: pre-wrap;
  overflow-wrap: anywhere; font: 13px/1.75 Consolas, monospace; background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter); border-radius: 4px; color: var(--el-text-color-primary); }
</style>

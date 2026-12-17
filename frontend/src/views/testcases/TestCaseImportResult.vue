<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="min(780px, calc(100vw - 28px))"
    align-center
    append-to-body
    :close-on-click-modal="false"
    @closed="emit('closed')"
  >
    <div ref="report" class="import-result">
      <div class="import-result__summary">
        <p class="import-result__filename">{{ result.fileName }}</p>
        <div class="import-result__counts">
          <span>已导入 <strong>{{ result.imported }}</strong> 条用例</span>
          <span v-if="issues.affectedRows" class="import-result__affected">
            有 <strong>{{ issues.affectedRows }}</strong> 行存在问题
          </span>
        </div>
      </div>

      <p v-if="message" class="import-result__message">{{ message }}</p>

      <el-table v-if="issues.groups.length" :data="issues.groups" max-height="min(360px, 45vh)" stripe border>
        <el-table-column prop="reason" label="失败原因" min-width="170" />
        <el-table-column label="文件行号" min-width="130">
          <template #default="{ row }">
            <div class="import-result__rows">{{ row.ranges || '—' }}</div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <template #footer>
      <el-button v-if="message || issues.groups.length" :icon="CopyDocument" @click="copyReport">
        复制失败明细
      </el-button>
      <el-button type="primary" @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { CopyDocument } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

const props = defineProps({
  result: { type: Object, required: true },
})
const emit = defineEmits(['closed'])
const visible = ref(true)
const report = ref(null)
const title = computed(() => props.result.imported > 0 ? '部分导入成功' : '导入失败')
const message = computed(() => {
  const value = props.result.message
  if (typeof value !== 'string') return ''
  if (value === 'Missing required column: 用例标题') return '导入文件缺少「用例标题」列。'
  return value.replace(/^导入失败[：:]\s*/, '')
})

function formatRowRanges(rows) {
  const sorted = [...rows].sort((a, b) => a - b)
  const ranges = []
  for (let index = 0; index < sorted.length; index++) {
    const start = sorted[index]
    while (sorted[index + 1] === sorted[index] + 1) index++
    const end = sorted[index]
    ranges.push(start === end ? String(start) : `${start}–${end}`)
  }
  return ranges.join('、')
}

const issues = computed(() => {
  const rowsByReason = new Map()
  const allRows = new Set()
  for (const error of props.result.errors) {
    const entry = error.match(/^第\s*(\d+)\s*行\s*[：:]\s*([\s\S]+)$/)
    const reason = (entry?.[2] ?? error).trim()
    if (!rowsByReason.has(reason)) rowsByReason.set(reason, new Set())
    if (entry) {
      const row = Number(entry[1])
      rowsByReason.get(reason).add(row)
      allRows.add(row)
    }
  }
  return {
    groups: [...rowsByReason].map(([reason, rows]) => ({ reason, ranges: formatRowRanges(rows) })),
    affectedRows: allRows.size,
  }
})

async function copyReport() {
  const content = [
    `${title.value} · ${props.result.fileName}`,
    `已导入 ${props.result.imported} 条用例`,
    message.value,
    ...props.result.errors,
  ].filter(Boolean).join('\n')

  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(content)
      ElMessage.success('已复制失败明细')
      return
    }
  } catch {
    // Try selection-based copying if the browser blocks clipboard access.
  }

  if (!report.value) return
  const previousFocus = document.activeElement
  const field = document.createElement('textarea')
  field.className = 'import-result__clipboard'
  field.value = content
  field.readOnly = true
  report.value.append(field)
  try {
    field.select()
    if (document.execCommand('copy')) {
      ElMessage.success('已复制失败明细')
      return
    }
  } catch {
    // The report text remains selectable when copying is unavailable.
  } finally {
    field.remove()
    previousFocus?.focus({ preventScroll: true })
  }
  ElMessage.error('复制失败，请选中明细手动复制')
}
</script>

<style scoped>
.import-result {
  display: grid;
  gap: 12px;
  min-width: 0;
}

.import-result__summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 20px;
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-light);
}

.import-result__filename {
  flex: 1 1 180px;
  min-width: 0;
  margin: 0;
  color: var(--el-text-color-primary);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.import-result__counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
}

.import-result__affected strong {
  color: var(--el-color-danger);
}

.import-result__message {
  max-height: min(180px, 24vh);
  margin: 0;
  overflow-y: auto;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.import-result__rows {
  max-height: 4.5em;
  overflow-y: auto;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}

.import-result :deep(.import-result__clipboard) {
  position: fixed;
  inset: 0 auto auto 0;
  opacity: 0;
  pointer-events: none;
}
</style>

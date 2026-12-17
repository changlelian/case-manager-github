<template>
  <section class="case-index" aria-label="报告用例列表">
    <div class="context">
      <span>{{ run.project_name }} · {{ run.version_name }}</span>
      <span v-if="run.plan_name">执行计划　{{ run.plan_name }} · R{{ run.plan_revision }}</span>
      <span>执行节点　{{ run.node_name }}</span>
    </div>
    <div v-if="explorations.length" class="context">
      <strong>模块自主探索</strong>
      <el-button v-for="item in explorations" :key="item.id" type="primary" link :title="item.goal"
        :disabled="!available(item)" @click="openRow(item)">{{ item.module }}（{{ item.event_count }} 条记录）</el-button>
    </div>
    <div class="list-bar">
      <h3>测试用例（{{ filtered.length === cases.length ? cases.length : filtered.length + ' / ' + cases.length }}）</h3>
      <el-input v-model="query" :prefix-icon="Search" placeholder="搜索 ID、标题或模块" clearable aria-label="搜索报告用例" />
      <el-select v-model="outcome" placeholder="全部结果" clearable aria-label="筛选用例结果">
        <el-option v-for="(count, key) in counts" :key="key" :label="caseStatusLabels[key] + '（' + count + '）'" :value="key" />
      </el-select>
      <el-button v-if="setup" link type="primary" :icon="Monitor" @click="$emit('open', setup.id)">启动与环境检查</el-button>
    </div>
    <el-table :data="visibleRows" row-key="id" border stripe max-height="52vh" empty-text="暂无匹配用例"
      :row-class-name="rowClass" @row-click="openRow">
      <el-table-column label="用例 ID" width="92">
        <template #default="{ row }">#{{ row.id }}</template>
      </el-table-column>
      <el-table-column prop="title" label="用例标题" min-width="240" />
      <el-table-column prop="module" label="模块" min-width="120" show-overflow-tooltip />
      <el-table-column label="用例结果" width="114" align="center">
        <template #default="{ row }"><CaseOutcome :status="row.outcome" /></template>
      </el-table-column>
      <el-table-column label="报告来源" width="120">
        <template #default="{ row }">{{ row.native ? 'Midscene.js' : row.event_count ? '日志回放' : '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" width="116" fixed="right">
        <template #default="{ row }">
          <el-button v-if="available(row)" type="primary" link :icon="DataAnalysis"
            :aria-label="'查看用例 #' + row.id + ' 报告'" @click.stop="openRow(row)">查看详情</el-button>
          <span v-else class="muted">{{ ['running', 'pending', 'cancelling'].includes(row.outcome) ? '等待回传' : '暂无报告' }}</span>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="filtered.length > pageSize" v-model:current-page="page" :page-size="pageSize"
      :total="filtered.length" layout="prev, pager, next" />
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { DataAnalysis, Monitor, Search } from '@element-plus/icons-vue'
import CaseOutcome from './CaseOutcome.vue'
import { caseStatusLabels, matchingLogCases } from './executionLogs'

const props = defineProps({
  run: { type: Object, required: true },
  entries: { type: Array, required: true },
  selectedId: [Number, String],
})
const emit = defineEmits(['open'])
const query = ref('')
const outcome = ref('')
const page = ref(1)
const pageSize = 10
const selected = ref(null)
const setup = computed(() => props.entries.find(item => item.id === 0))
const explorations = computed(() => props.entries.filter(item => item.exploration))
const cases = computed(() => props.entries.filter(item => item.id !== 0 && !item.exploration))
const counts = computed(() => {
  const totals = {}
  for (const item of cases.value) totals[item.outcome] = (totals[item.outcome] || 0) + 1
  return totals
})
const filtered = computed(() => matchingLogCases(cases.value, query.value)
  .filter(item => !outcome.value || item.outcome === outcome.value))
const visibleRows = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const available = item => item.native || item.event_count > 0
const rowClass = ({ row }) => available(row) ? (row.id === selected.value ? 'available selected' : 'available') : ''

watch([query, outcome], () => { page.value = 1 })
watch(counts, values => { if (outcome.value && !values[outcome.value]) outcome.value = '' })
watch(() => props.selectedId, id => { if (id != null) selected.value = id })

function openRow(row) {
  if (!available(row)) return
  emit('open', row.id)
}
</script>

<style scoped>
.case-index { padding: 0 20px 18px; }
.context, .list-bar { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; }
.context { font-size: 13px; color: var(--el-text-color-regular); padding: 14px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
.list-bar { padding: 14px 0; }
h3 { font-size: 15px; color: var(--el-text-color-primary); margin: 0; }
.list-bar .el-input { width: min(250px, 100%); }
.list-bar .el-select { width: 150px; }
.list-bar .el-button { margin-left: auto; }
.case-index :deep(.available) { cursor: pointer; }
.case-index :deep(.selected td.el-table__cell) { background: var(--el-color-primary-light-9); }
.muted { color: var(--el-text-color-secondary); font-size: 13px; }
.el-pagination { justify-content: flex-end; margin-top: 14px; }
</style>

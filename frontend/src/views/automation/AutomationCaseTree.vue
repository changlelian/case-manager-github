<template>
  <div class="filter">
    <el-input v-model="search" clearable :prefix-icon="Search" placeholder="搜索 ID、模块、用例标题" aria-label="搜索 ID、模块、用例标题" />
    <div class="filter-options">
      <el-checkbox v-model="onlyIssues">{{ filterLabel }}（{{ issueCount }}）</el-checkbox>
      <el-button v-if="modules.length > 1" link type="primary" @click="toggleAll">
        {{ allExpanded ? '全部收起' : '全部展开' }}
      </el-button>
    </div>
  </div>
  <div class="case-list">
    <el-auto-resizer v-if="modules.length">
      <template #default="{ height }">
        <el-tree-v2 ref="tree" :data="modules" :height="height" :item-size="54" :indent="24"
          :props="{ label: 'title' }" :expand-on-click-node="false"
          aria-label="按模块查看用例" @node-click="clickNode"
          @node-expand="expanded.add($event.id)" @node-collapse="expanded.delete($event.id)">
          <template #default="{ node, data }">
            <button v-if="!node.isLeaf" type="button" class="module-row" :aria-expanded="node.expanded">
              <el-icon><FolderOpened v-if="node.expanded" /><Folder v-else /></el-icon>
              <span :title="data.title">{{ data.title }}</span>
              <small>{{ data.children.length }} 条</small>
            </button>
            <button v-else type="button" class="case-row" :disabled="disabled"
              :aria-current="data.id === current?.id" :title="data.title">
              <span class="case-meta">
                <span>#{{ data.id }}</span>
                <small><slot name="status" :row="data" /></small>
              </span>
              <span class="case-name">{{ data.title }}</span>
            </button>
            <slot v-if="node.isLeaf" name="action" :row="data" />
          </template>
        </el-tree-v2>
      </template>
    </el-auto-resizer>
    <el-empty v-else :image-size="60" description="无匹配用例" />
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Folder, FolderOpened, Search } from '@element-plus/icons-vue'
import { planModuleName, planModuleTree } from './planUi'

const props = defineProps({
  rows: { type: Array, required: true },
  current: Object,
  disabled: Boolean,
  filterLabel: { type: String, required: true },
  issueCount: { type: Number, required: true },
})
const emit = defineEmits(['select'])
const search = defineModel('search', { type: String, required: true })
const onlyIssues = defineModel('onlyIssues', { type: Boolean, required: true })
const tree = ref(null)
const expanded = ref(new Set())
const modules = computed(() => planModuleTree(props.rows))
const expandedKeys = computed(() => modules.value.map(group => group.id).filter(id => expanded.value.has(id)))
const allExpanded = computed(() => expandedKeys.value.length === modules.value.length)

// Drop removed keys before Tree V2 replaces its node map. Collapsing on every poll resets the scroll position.
watch(modules, (next, previous) => {
  const remaining = new Set(next.map(group => group.id))
  if (previous.some(group => !remaining.has(group.id))) {
    tree.value?.setExpandedKeys(expandedKeys.value)
  }
  if (search.value.trim() || onlyIssues.value) {
    for (const group of previous) remaining.delete(group.id)
    for (const id of remaining) expanded.value.add(id)
  }
})
watch([tree, expandedKeys], ([instance, keys]) => instance?.setExpandedKeys(keys), { flush: 'post' })
function expandModules(open) {
  expanded.value = new Set(open ? modules.value.map(group => group.id) : [])
}
function toggleAll() {
  expandModules(!allExpanded.value)
  nextTick(() => tree.value?.scrollTo(0))
}
function clickNode(data, node) {
  if (node.isLeaf) return emit('select', data)
  if (expanded.value.has(data.id)) expanded.value.delete(data.id)
  else expanded.value.add(data.id)
}

async function reveal() {
  const row = props.current
  if (!row || !props.rows.some(item => item.id === row.id)) return
  expanded.value.add(planModuleName(row))
  await nextTick()
  tree.value?.scrollToNode(row.id)
}
defineExpose({ reveal })

watch(() => props.current?.id, reveal)
watch([search, onlyIssues], () => {
  const filtering = !!search.value.trim() || onlyIssues.value
  expandModules(filtering)
  if (!filtering && modules.value.length) {
    expanded.value.add(props.current ? planModuleName(props.current) : modules.value[0].id)
  }
  if (props.current && props.rows.some(item => item.id === props.current.id)) reveal()
  else nextTick(() => tree.value?.scrollTo(0))
}, { immediate: true })
</script>

<style scoped>
.filter { padding: 14px 14px 3px; display: grid; gap: 5px; border-bottom: 1px solid var(--el-border-color-lighter); }
.filter-options, .module-row { display: flex; align-items: center; gap: 8px; }
.filter-options, .case-meta { justify-content: space-between; }
.case-meta { display: flex; align-items: center; gap: 10px; color: var(--el-text-color-secondary); font-size: 13px; }
.filter-options .el-checkbox { margin-right: 0; }
.filter-options .el-button { font-size: 12px; }
.case-list { min-height: 0; flex: 1; }
.case-list :deep(.el-tree-node__content) { padding-right: 14px; }
.case-list :deep(.el-tree-node__expand-icon.is-leaf) { display: none; }
.case-list button {
  flex: 1; min-width: 0; height: 100%; text-align: left; padding: 0; cursor: pointer;
  border: 0; background: none; color: var(--el-text-color-regular); font: inherit;
}
.case-list button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.case-list .module-row { color: var(--el-text-color-primary); font-weight: 600; }
.module-row .el-icon { color: var(--el-color-primary); font-size: 17px; }
.module-row small { margin-left: auto; font-weight: 400; color: var(--el-text-color-secondary); }
.case-list .case-row { position: relative; padding-left: 16px; }
.case-row::before {
  content: ''; position: absolute; inset: 0 auto 0 0; width: 1px; background: var(--el-border-color-light);
}
.case-row::after {
  content: ''; position: absolute; top: 50%; left: 0; width: 10px; height: 1px; background: var(--el-border-color-light);
}
.case-list :deep(.el-tree-node__content:has([aria-current="true"])) {
  background: var(--el-color-primary-light-9); box-shadow: inset 3px 0 var(--el-color-primary);
}
.case-list .case-row[aria-current="true"] { color: var(--el-color-primary); }
.module-row span, .case-name { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.case-list small { white-space: nowrap; font-size: 12px; }
.case-name { display: block; margin-top: 3px; line-height: 20px; }
@media (max-width: 650px) {
  .case-list { flex: none; height: 216px; }
}
</style>

import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmBatchDelete } from '../../composables/confirmBatchDelete.js'

export function pageAfterDelete(page, total, removed, pageSize) {
  return Math.min(page, Math.max(1, Math.ceil((total - removed) / pageSize)))
}

export function useBatchDelete(rows, { label, warning, remove, reload, disabledReason = () => '' }) {
  const selected = reactive(new Set())
  const busy = ref(false)
  const available = computed(() => rows.value.filter(row => !disabledReason(row)))
  const chosen = computed(() => available.value.filter(row => selected.has(row.id)))
  const count = computed(() => chosen.value.length)

  // Polling replaces row objects. Keep checked IDs only while still visible and eligible.
  watch(available, items => {
    const visible = new Set(items.map(row => row.id))
    for (const id of selected) if (!visible.has(id)) selected.delete(id)
  })

  function toggle(row, checked) {
    if (busy.value || disabledReason(row)) return
    if (checked) selected.add(row.id)
    else selected.delete(row.id)
  }

  function selectAll(checked) {
    if (busy.value) return
    selected.clear()
    if (checked) for (const row of available.value) selected.add(row.id)
  }

  async function confirmDelete() {
    if (busy.value || !count.value) return
    const targets = [...chosen.value]
    busy.value = true
    try {
      const { deleted } = await confirmBatchDelete({
        label,
        count: targets.length,
        message: `确定删除选中的 ${targets.length} 条${label}吗？${warning}`,
        remove: () => remove(targets),
      })
      selected.clear()
      ElMessage.success(`已删除 ${deleted} 条${label}`)
      await reload(targets)
    } catch (error) {
      if (error === 'cancel' || error === 'close') return
      ElMessage.error(error.response?.data?.detail || '删除' + label + '失败，请刷新列表后重试')
      if ([404, 409].includes(error.response?.status)) {
        selected.clear()
        await reload([])
      }
    } finally {
      busy.value = false
    }
  }

  return reactive({
    label, count, busy, disabledReason, toggle, selectAll, confirmDelete,
    clear: () => selected.clear(),
    checked: id => selected.has(id),
    buttonLabel: computed(() => count.value ? `批量删除（${count.value}）` : '批量删除'),
    canSelectAll: computed(() => !busy.value && available.value.length > 0),
    allSelected: computed(() => count.value > 0 && count.value === available.value.length),
    indeterminate: computed(() => count.value > 0 && count.value < available.value.length),
  })
}

import test from 'node:test'
import assert from 'node:assert/strict'
import { ref, nextTick } from 'vue'
import { useBatchDelete, pageAfterDelete } from '../src/views/automation/useBatchDelete.js'

test('selection is limited to visible deletable rows and survives a background refresh', async () => {
  const rows = ref([{ id: 1 }, { id: 2 }, { id: 3, busy: true }])
  const batch = useBatchDelete(rows, { label: '执行节点', disabledReason: row => row.busy ? '使用中' : '' })
  batch.toggle(rows.value[2], true)
  assert.equal(batch.count, 0)
  batch.toggle(rows.value[0], true)
  assert.equal(batch.indeterminate, true)
  batch.selectAll(true)
  assert.equal(batch.allSelected, true)
  assert.equal(batch.count, 2)
  rows.value = [{ id: 1, busy: true }, { id: 2 }, { id: 3 }]
  await nextTick()
  assert.equal(batch.count, 1)
  assert.equal(batch.checked(2), true)
  assert.equal(batch.checked(1), false)
  rows.value = [{ id: 4 }]
  await nextTick()
  rows.value = [{ id: 2 }]
  await nextTick()
  assert.equal(batch.count, 0)
})

test('deleting the last page moves back one page without resetting other pages', () => {
  assert.equal(pageAfterDelete(3, 43, 3, 20), 2)
  assert.equal(pageAfterDelete(3, 43, 2, 20), 3)
  assert.equal(pageAfterDelete(2, 100, 20, 20), 2)
  assert.equal(pageAfterDelete(1, 3, 3, 20), 1)
})

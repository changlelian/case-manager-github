import { test } from 'node:test'
import assert from 'node:assert/strict'
import { planModuleTree } from '../src/views/automation/planUi.js'

test('group interleaved cases by module without changing plan order or case references', () => {
  const rows = [
    { id: 1, module: '新建工件库' }, { id: 2, module: '新建 JOB' },
    { id: 3, module: '新建工件库' }, { id: 4, module: '  ' }, { id: 5, module: null },
  ]
  const tree = planModuleTree(rows)
  assert.deepEqual(tree.map(m => m.title), ['新建工件库', '新建 JOB', '未分模块'])
  assert.deepEqual(tree.map(m => m.children.map(c => c.id)), [[1, 3], [2], [4, 5]])
  assert.equal(tree[0].children[1], rows[2])
  assert.deepEqual(rows.map(c => c.id), [1, 2, 3, 4, 5])
})

test('group all filtered rows across the old page boundary, omitting empty modules', () => {
  const items = Array.from({ length: 56 }, (_, id) => ({ id, module: id % 2 ? '一' : '二' }))
  const tree = planModuleTree(items.filter(row => row.id % 2))
  assert.equal(tree.length, 1)
  assert.equal(tree[0].children.length, 28)
  assert.deepEqual(planModuleTree([]), [])
})

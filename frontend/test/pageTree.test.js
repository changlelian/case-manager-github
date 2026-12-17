import { test } from 'node:test'
import assert from 'node:assert/strict'
import { pageTree, pagePath } from '../src/views/automation/pageTree.js'

const info = { project: 1, version: 1, node: 1, module: '工件库', node_name: '台架' }
const rows = [
  { ...info, id: 2, name: '工件库管理', parent: 1 },
  { ...info, id: 1, name: '主界面', parent: null },
  { ...info, id: 3, name: '复制工件库', parent: 2, entrances: [{parent: 2}, {parent: 1}] },
  { ...info, id: 4, name: '主界面', parent: null, node: 2 },
]
test('groups pages by project, version, node and module, not by caption', () => {
  const groups = pageTree(rows)
  assert.equal(groups.length, 2)
  assert.equal(groups[0].children.length, 1)
  assert.equal(groups[0].children[0].children[0].children[0].id, 3)
  assert.equal(pagePath(rows, rows[2]), '主界面 / 工件库管理 / 复制工件库')
  assert.equal(pagePath(rows, rows[3]), '主界面')
})
test('missing ancestors and cyclic input cannot hang a page path', () => {
  const row = { id: 8, parent: 8, name: '弹窗' }
  assert.equal(pagePath([row], row), '弹窗')
  assert.equal(pageTree([rows[0]])[0].children[0].label, '工件库管理')
})

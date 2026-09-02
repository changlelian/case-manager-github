import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const dashboardPath = fileURLToPath(new URL('../src/views/Dashboard.vue', import.meta.url))

test('shows dated release notes to every dashboard user', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /<h3>更新说明<\/h3>/)
  assert.match(dashboardSource, /全员可见/)
  assert.match(dashboardSource, /v-for="note in releaseNotes"/)
  assert.match(dashboardSource, /\{\{ note\.date \}\}/)
  assert.match(dashboardSource, /\{\{ item \}\}/)
  assert.match(dashboardSource, /const releaseNotes = \[/)
})

test('documents the complete v2.1.0 scope by functional area', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  ;[
    '用例库与版本管理',
    '导入与批量维护',
    '工作台与使用体验',
    '品牌与通知',
    '用例基线',
    '用例执行',
    '基线库',
    '执行库',
    '按优先级导入',
    '按用例类型导入',
    '按模块导入',
    '飞书',
    '山东奥太测试用例管理系统',
  ].forEach(item => assert.match(dashboardSource, new RegExp(item)))
})

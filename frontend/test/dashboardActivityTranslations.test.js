import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const dashboardPath = fileURLToPath(new URL('../src/views/Dashboard.vue', import.meta.url))

test('renders recent operation actions and content in Chinese', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /\{\{ getLogActionLabel\(row\.action\) \}\}/)
  assert.match(dashboardSource, /\{\{ getLogContent\(row\.content\) \}\}/)
  assert.match(dashboardSource, /Create:\s*'新建'/)
  assert.match(dashboardSource, /Update:\s*'更新'/)
  assert.match(dashboardSource, /Delete:\s*'删除'/)
  assert.match(dashboardSource, /'Created test case':\s*'创建测试用例'/)
  assert.match(dashboardSource, /'Moved to Recycle Bin':\s*'已移入回收站'/)
})

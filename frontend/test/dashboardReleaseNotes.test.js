import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const dashboardPath = fileURLToPath(new URL('../src/views/Dashboard.vue', import.meta.url))

test('shows the current package release and retains prior notes', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')
  const { version } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'))
  const latestVersion = dashboardSource.match(/const releaseNotes = \[\s*\{\s*date: '[^']+',\s*version: 'v([^']+)'/)?.[1]
  assert.equal(latestVersion, version)
  assert.match(dashboardSource, /date: '2026-11-18',\s*version: 'v3\.2\.0'/)
  assert.match(dashboardSource, /MCP 与外部用例查询/)
  assert.match(dashboardSource, /自定义分配支持多选成员平均分配/)
  assert.match(dashboardSource, /date: '2026-11-11',\s*version: 'v3\.1\.1'/)
  assert.match(dashboardSource, /用例导出包含 ID/)
  assert.match(dashboardSource, /导出 Excel 或 CSV 时，第一列包含/)

  assert.match(dashboardSource, /date: '2026-11-07',\s*version: 'v3\.1\.0'/)
  assert.match(dashboardSource, /用例任务支持自定义分配/)
  assert.match(dashboardSource, /按模块分配/)
  assert.match(dashboardSource, /跨模块、跨页/)
  assert.match(dashboardSource, /单独确认重置/)

  assert.match(dashboardSource, /date: '2026-11-05',\s*version: 'v3\.1\.0'/)
  assert.match(dashboardSource, /外部测试用例只读 API/)
  assert.match(dashboardSource, /成员执行情况/)
})

test('shows the newest dated release notes and collapses historical releases', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /<h3>更新说明<\/h3>/)
  assert.match(dashboardSource, /全员可见/)
  assert.match(dashboardSource, /v-for="note in latestReleaseNotes"/)
  assert.match(dashboardSource, /v-if="historicalReleaseNotes\.length"/)
  assert.match(dashboardSource, /<el-collapse[^>]*v-model="activeReleaseHistory"/)
  assert.match(dashboardSource, /const activeReleaseHistory = ref\(\[\]\)/)
  assert.match(dashboardSource, /const latestReleaseDate = computed/)
  assert.match(dashboardSource, /const latestReleaseNotes = computed/)
  assert.match(dashboardSource, /const historicalReleaseNotes = computed/)
  assert.match(dashboardSource, /\{\{ note\.date \}\}/)
  assert.match(dashboardSource, /\{\{ item \}\}/)
  assert.match(dashboardSource, /const releaseNotes = \[/)
  assert.match(dashboardSource, /v3\.0\.0/)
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

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const dashboardPath = fileURLToPath(new URL('../src/views/Dashboard.vue', import.meta.url))

test('uses a high-contrast dashboard hero while preserving three live metrics', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /class="dashboard-hero"/)
  assert.match(dashboardSource, /class="hero-grid"/)
  assert.match(dashboardSource, /class="metric-grid"/)
  assert.match(dashboardSource, /class="metric-card(?:\s|\")/)
  assert.match(dashboardSource, /\.dashboard-hero\s*\{/)
  assert.match(dashboardSource, /background:\s*radial-gradient/)
  assert.match(dashboardSource, /@media \(prefers-reduced-motion: reduce\)/)
})

test('prioritizes version distribution in a compact desktop layout', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /<el-col :xs="24" :md="15">[\s\S]*?当前版本用例分布/)
  assert.match(dashboardSource, /<el-col :xs="24" :md="9">[\s\S]*?参与的项目/)
  assert.match(dashboardSource, /min-height:\s*164px/)
  assert.match(dashboardSource, /grid-template-columns:\s*minmax\(240px, 0\.85fr\) minmax\(0, 1\.5fr\)/)
})

test('keeps recent operations separate from the release notes card', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /class="dashboard-card panel-card recent-logs-card"/)
  assert.match(dashboardSource, /\.recent-logs-card\s*\{\s*margin-bottom:\s*18px;/)
})

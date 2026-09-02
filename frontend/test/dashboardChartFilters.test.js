import assert from 'node:assert/strict'
import test from 'node:test'

import { buildDashboardChartParams, toDashboardProjectOptions } from '../src/composables/dashboardChartFilters.js'

test('adds an all-projects option before accessible dashboard projects', () => {
  assert.deepEqual(
    toDashboardProjectOptions([
      { id: 3, name: '焊接控制系统' },
      { id: 8, name: '激光焊缝跟踪系统' },
    ]),
    [
      { label: '全部项目', value: 'all' },
      { label: '焊接控制系统', value: '3' },
      { label: '激光焊缝跟踪系统', value: '8' },
    ],
  )
})

test('keeps the all-project selection visible without filtering the chart', () => {
  assert.deepEqual(buildDashboardChartParams('all', 'month'), { log_range: 'month' })
  assert.deepEqual(buildDashboardChartParams('8', 'day'), { project: '8', log_range: 'day' })
})

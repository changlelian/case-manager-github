import assert from 'node:assert/strict'
import test from 'node:test'

import { toProjectNavigationItems, toTestCaseVersionRows } from '../src/composables/testCaseVersionOverview.js'

test('flattens project versions into entries that can open the correct case library', () => {
  const rows = toTestCaseVersionRows([
    {
      id: 8,
      name: '焊接控制系统',
      versions: [
        { id: 81, name: 'v2.1.0', category: 'dev_library', status: 'active', case_count: 12 },
        { id: 82, name: 'v2.1.0', category: 'case_library', status: 'released', case_count: 0 },
      ],
    },
  ])

  assert.deepEqual(rows, [
    {
      versionId: 81,
      versionName: 'v2.1.0',
      projectId: 8,
      projectName: '焊接控制系统',
      library: 'dev_library',
      libraryLabel: '执行库',
      status: 'active',
      releaseDate: undefined,
      caseCount: 12,
    },
    {
      versionId: 82,
      versionName: 'v2.1.0',
      projectId: 8,
      projectName: '焊接控制系统',
      library: 'case_library',
      libraryLabel: '基线库',
      status: 'released',
      releaseDate: undefined,
      caseCount: 0,
    },
  ])
})

test('returns only execution-library versions for the case-execution entry', () => {
  const rows = toTestCaseVersionRows([
    {
      id: 8,
      name: '焊接控制系统',
      versions: [
        { id: 81, name: 'v2.1.0', category: 'dev_library', status: 'active' },
        { id: 82, name: 'v2.1.0', category: 'case_library', status: 'released' },
      ],
    },
  ], 'dev_library')

  assert.deepEqual(rows.map(row => row.versionId), [81])
})

test('creates project navigation items with each project version count', () => {
  const items = toProjectNavigationItems([
    {
      id: 8,
      name: '焊接控制系统',
      versions: [{ id: 81 }, { id: 82 }],
    },
    {
      id: 9,
      name: '切割控制系统',
      versions: [],
    },
  ])

  assert.deepEqual(items, [
    { id: '8', name: '焊接控制系统', versionCount: 2 },
    { id: '9', name: '切割控制系统', versionCount: 0 },
  ])
})

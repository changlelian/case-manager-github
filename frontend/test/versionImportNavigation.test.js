import assert from 'node:assert/strict'
import test from 'node:test'

import { buildVersionImportDestination } from '../src/composables/versionImportNavigation.js'

test('opens a baseline version in its case library import context', () => {
  assert.deepEqual(
    buildVersionImportDestination({
      id: 18,
      project: 3,
      project_name: '焊接控制系统',
      name: 'v2.1.0',
      category: 'case_library',
    }),
    {
      name: 'ProjectTestCaseList',
      params: { projectId: '3' },
      query: {
        version: '18',
        library: 'case_library',
        versionName: '焊接控制系统 · 基线库 · v2.1.0',
      },
    },
  )
})

test('opens an execution version in its execution-library import context', () => {
  assert.deepEqual(
    buildVersionImportDestination({
      id: 21,
      project: 5,
      project_name: '激光焊缝跟踪系统',
      name: 'v4.3.1',
      category: 'dev_library',
    }).query.library,
    'dev_library',
  )
})

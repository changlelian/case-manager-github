import assert from 'node:assert/strict'
import test from 'node:test'

import { getProjectVersions } from '../src/composables/projectVersionFilters.js'

const projects = [
  {
    id: 1,
    versions: [
      { id: 11, name: '研发版', category: 'dev_library' },
      { id: 12, name: '测试版', category: 'case_library' },
      { id: 13, name: '旧版', category: '' },
    ],
  },
]

test('shows only the selected project library versions', () => {
  assert.deepEqual(
    getProjectVersions(projects, '1', 'case_library').map(version => version.id),
    [12, 13],
  )
})

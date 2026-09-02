import assert from 'node:assert/strict'
import test from 'node:test'

import { groupVersionsByProject } from '../src/composables/historyImportOptions.js'

test('groups source versions by their project for the import selector', () => {
  const grouped = groupVersionsByProject([
    { id: 11, name: 'v1.0.0', project_name: '智能焊接系统' },
    { id: 12, name: 'v1.1.0', project_name: '智能焊接系统' },
    { id: 21, name: 'v2.0.0', project_name: '激光焊缝跟踪系统' },
  ])

  assert.deepEqual(grouped, [
    {
      projectName: '智能焊接系统',
      versions: [
        { id: 11, name: 'v1.0.0', project_name: '智能焊接系统' },
        { id: 12, name: 'v1.1.0', project_name: '智能焊接系统' },
      ],
    },
    {
      projectName: '激光焊缝跟踪系统',
      versions: [{ id: 21, name: 'v2.0.0', project_name: '激光焊缝跟踪系统' }],
    },
  ])
})

test('loads source versions from only the selected project and library', async () => {
  const { buildHistoryVersionParams } = await import('../src/composables/historyImportOptions.js')

  assert.deepEqual(buildHistoryVersionParams('42', 'dev_library'), {
    project: '42',
    category: 'dev_library',
    page_size: 100,
  })
})

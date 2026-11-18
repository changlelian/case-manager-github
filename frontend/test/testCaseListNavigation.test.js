import assert from 'node:assert/strict'
import test from 'node:test'

import { getAdjacentCase, getCasePosition } from '../src/views/testcases/testCaseListNavigation.js'

test('moves across pages with the same applied filters and ordering', async () => {
  const scope = {
    params: { project: 48, version: 71, module: '焊接控制', ordering: '-id' },
    page: 1,
    pageSize: 2,
    total: 5,
    rows: [{ id: 9 }, { id: 8 }],
  }
  const requests = []
  const next = await getAdjacentCase(scope, 8, 1, async (params) => {
    requests.push(params)
    return { count: 5, results: [{ id: 7 }, { id: 6 }] }
  })

  assert.deepEqual(requests, [{ project: 48, version: 71, module: '焊接控制', ordering: '-id', page: 2, page_size: 2 }])
  assert.equal(next.caseId, 7)
  assert.equal(getCasePosition(next.scope, next.caseId), 3)
  assert.equal(next.scope.page, 2)
  assert.deepEqual(next.scope.rows.map(row => row.id), [7, 6])
})

test('keeps same-page movement local and disables movement past list ends', async () => {
  const scope = { params: { ordering: 'id' }, page: 1, pageSize: 2, total: 2, rows: [{ id: 4 }, { id: 5 }] }
  const fetchPage = () => { throw new Error('same-page or boundary movement must not fetch') }
  const next = await getAdjacentCase(scope, 4, 1, fetchPage)
  assert.equal(next.caseId, 5)
  assert.equal(await getAdjacentCase(scope, 4, -1, fetchPage), null)
  assert.equal(await getAdjacentCase(scope, 5, 1, fetchPage), null)
  assert.equal(await getAdjacentCase(scope, 99, 1, fetchPage), null)
})

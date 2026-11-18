import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const selectionUrl = new URL('../src/views/testcases/customAssignmentSelection.js', import.meta.url)
const assignmentPath = fileURLToPath(new URL('../src/views/testcases/TaskAssignment.vue', import.meta.url))
const customPath = fileURLToPath(new URL('../src/views/testcases/CustomAssignment.vue', import.meta.url))
const apiPath = fileURLToPath(new URL('../src/api/customAssignments.js', import.meta.url))

test('keeps chosen cases across pages and removes only explicitly unchecked cases', async () => {
  const selection = await import(selectionUrl).catch(() => ({}))
  assert.equal(typeof selection.selectPage, 'function')
  const first = selection.selectPage(new Map(), [{ id: 1, status: 'pending', module: 'A' }], true)
  const second = selection.selectPage(first, [{ id: 2, status: 'pending', module: 'B' }], true)
  assert.deepEqual([...second.keys()], [1, 2])
  const third = selection.selectPage(second, [{ id: 1, status: 'pending', module: 'A' }], false)
  assert.deepEqual([...third.keys()], [2])
})

test('removes completed results when the include-executed switch turns off', async () => {
  const selection = await import(selectionUrl).catch(() => ({}))
  assert.equal(typeof selection.excludeExecuted, 'function')
  const selected = new Map([
    [1, { id: 1, status: 'pending' }],
    [2, { id: 2, status: 'pass' }],
    [3, { id: 3, status: 'na' }],
  ])
  assert.deepEqual([...selection.excludeExecuted(selected).keys()], [1])
})

test('builds a project and execution-version scoped preview request', async () => {
  const selection = await import(selectionUrl).catch(() => ({}))
  assert.equal(typeof selection.buildPreviewPayload, 'function')
  assert.deepEqual(selection.buildPreviewPayload({
    projectId: 48,
    versionId: 71,
    userId: 6,
    selected: new Map([[12, { id: 12 }], [11, { id: 11 }]]),
    includeExecuted: true,
  }), {
    project_id: 48,
    version_id: 71,
    user_id: 6,
    case_ids: [12, 11],
    include_executed: true,
  })
})

test('builds an average preview request and counts each member within one case', async () => {
  const selection = await import(selectionUrl).catch(() => ({}))
  assert.equal(typeof selection.buildAveragePreviewPayload, 'function')
  assert.deepEqual(selection.buildAveragePreviewPayload({
    projectId: 48,
    versionId: 71,
    userIds: [7, 9, 11, 12],
    selected: new Map([[12, { id: 12 }], [11, { id: 11 }]]),
    includeExecuted: false,
  }), {
    project_id: 48,
    version_id: 71,
    mode: 'average',
    user_ids: [7, 9, 11, 12],
    case_ids: [12, 11],
    include_executed: false,
  })
  assert.deepEqual(selection.averageCounts(17, 4), [5, 4, 4, 4])
  assert.deepEqual(selection.averageCounts(0, 4), [0, 0, 0, 0])
})

test('adds only a custom tab to the existing assignment page and reuses its detail dialog', () => {
  const source = readFileSync(assignmentPath, 'utf8')
  assert.match(source, /label="按模块分配"/)
  assert.match(source, /label="自定义分配"/)
  assert.match(source, /label="成员执行情况"/)
  assert.match(source, /v-if="canAssign && activeTab === 'modules'"/)
  assert.match(source, /<CustomAssignment[\s\S]*@assigned="fetchStats"[\s\S]*@open-case="openCaseDetail"/)
})

test('custom tab exposes filters, cross-page selection, preview and reset confirmation', () => {
  const source = readFileSync(customPath, 'utf8')
  const api = readFileSync(apiPath, 'utf8')
  assert.match(source, /el-pagination/)
  assert.match(source, /selectedCases/)
  assert.match(source, /includeExecuted/)
  assert.match(source, /resetConfirmed/)
  assert.match(source, /previewCustomAssignment/)
  assert.match(source, /confirmCustomAssignment/)
  assert.match(source, /v-model="assigneeIds"[\s\S]*multiple/)
  assert.match(source, /preview\.distribution/)
  assert.match(api, /custom-assignments\/cases\//)
  assert.match(api, /custom-assignments\/preview\//)
  assert.match(api, /custom-assignments\/confirm\//)
})

test('changing the execution scope invalidates a pending custom preview', () => {
  const source = readFileSync(customPath, 'utf8')
  const scopeWatcher = source.match(/watch\(\[\(\) => props\.projectId, \(\) => props\.versionId\], \(\) => \{([\s\S]*?)\}, \{ immediate: true \}\)/)?.[1]
  assert.ok(scopeWatcher)
  assert.match(scopeWatcher, /previewVisible\.value = false/)
  assert.match(scopeWatcher, /preview\.value = null/)
  assert.match(scopeWatcher, /previewRequestId \+= 1/)
  assert.match(source, /watch\(\[selectedCases, assigneeId, assigneeIds, assignmentMode, includeExecuted\]/)
})

test('page refresh updates the active custom case list along with statistics', () => {
  const parent = readFileSync(assignmentPath, 'utf8')
  const child = readFileSync(customPath, 'utf8')
  assert.match(parent, /@click="handleRefresh"/)
  assert.match(parent, /ref="customAssignmentRef"/)
  assert.match(parent, /customAssignmentRef\.value\?\.refresh\(\)/)
  assert.match(child, /defineExpose\(\{ refresh: fetchCases \}\)/)
})

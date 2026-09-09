import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const apiPath = fileURLToPath(new URL('../src/api/testcases.js', import.meta.url))
const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))

test('keeps member notes available in view mode and loads case logs page by page', () => {
  const apiSource = readFileSync(apiPath, 'utf8')
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(apiSource, /export const getTestCaseLogs = \(id, params = \{\}\) =>/)
  assert.match(formSource, /const canComment = computed\(\(\) => Boolean\(isExistingTestCase\.value\)\)/)
  assert.match(formSource, /const logsTotal = ref\(0\)/)
  assert.match(formSource, /const hasMoreLogs = computed\(\(\) => logs\.value\.length < logsTotal\.value\)/)
  assert.match(formSource, /getTestCaseLogs\(props\.testCaseId, \{ limit: logsPageSize, offset \}\)/)
  assert.match(formSource, /const loadMoreLogs = \(\) => fetchLogs\(\{ append: true \}\)/)
  assert.match(formSource, /@click="loadMoreLogs"/)
})

test('renders change records as compact localized timeline events', () => {
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(formSource, /const logActionLabels = \{[\s\S]*Update: '更新用例'/)
  assert.match(formSource, /const logFieldLabels = \{[\s\S]*assigned_to: '执行人'/)
  assert.match(formSource, /const getLogDetails = \(content\) =>/)
  assert.match(formSource, /class="log-event"/)
  assert.match(formSource, /class="log-change-row"/)
  assert.match(formSource, /v-if="hasMoreLogs"/)
  const logContainerStyles = formSource.match(/\.log-container\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(logContainerStyles, /padding:\s*0/)
  assert.doesNotMatch(logContainerStyles, /max-height:\s*300px/)
  assert.doesNotMatch(formSource, /<el-card class="log-card">/)
})

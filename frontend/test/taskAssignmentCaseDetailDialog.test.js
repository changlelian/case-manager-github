import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const source = readFileSync(fileURLToPath(new URL('../src/views/testcases/TaskAssignment.vue', import.meta.url)), 'utf8')
const formSource = readFileSync(fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url)), 'utf8')

test('member case title opens an in-page detail dialog without navigation', () => {
  assert.match(source, /@click="openCaseDetail\(row\.id\)"/)
  assert.doesNotMatch(source, /target="_blank"/)
  assert.doesNotMatch(source, /<router-link[\s\S]*?row\.title[\s\S]*?<\/router-link>/)
})

test('case detail is a separate view-mode dialog while the member list remains mounted', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?v-model:visible="caseDetailVisible"[\s\S]*?:mode="'view'"[\s\S]*?:test-case-id="selectedCaseId"/)
  assert.match(source, /const openCaseDetail = \(caseId\) => \{[\s\S]*?selectedCaseId\.value = caseId[\s\S]*?caseDetailVisible\.value = true/)
})

test('assignment detail hides the edit action without changing other detail entrances', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?:show-edit-action="false"[\s\S]*?\/>/)
  assert.match(formSource, /showEditAction:\s*\{[\s\S]*?default:\s*true/)
  assert.match(formSource, /v-if="showEditAction"[^>]*>编辑用例<\/el-button>/)
})

test('each selected case gets its own detail instance so stale loads cannot replace another case', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?:key="selectedCaseId"[\s\S]*?\/>/)
})

test('closing the detail does not change its key before Element Plus finishes closing', () => {
  assert.doesNotMatch(source, /@close="closeCaseDetail"/)
  assert.doesNotMatch(source, /const closeCaseDetail =/)
})

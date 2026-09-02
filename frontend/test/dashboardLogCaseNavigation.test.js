import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const dashboardPath = fileURLToPath(new URL('../src/views/Dashboard.vue', import.meta.url))
const caseListPath = fileURLToPath(new URL('../src/views/testcases/TestCaseList.vue', import.meta.url))
const caseFormPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))

test('opens a dashboard case from its project case list', () => {
  const dashboardSource = readFileSync(dashboardPath, 'utf8')

  assert.match(dashboardSource, /@click="openTestCase\(row\)"/)
  assert.match(dashboardSource, /name:\s*'ProjectTestCaseList'/)
  assert.match(dashboardSource, /projectId:\s*row\.project_id/)
  assert.match(dashboardSource, /version:\s*row\.version_id/)
  assert.match(dashboardSource, /caseId:\s*row\.test_case_id/)
})

test('removes dashboard case context after closing the case detail dialog', () => {
  const caseListSource = readFileSync(caseListPath, 'utf8')

  assert.match(caseListSource, /\(\)\s*=>\s*route\.query\.caseId/)
  assert.match(caseListSource, /formDialogMode\.value\s*=\s*'view'/)
  assert.match(caseListSource, /formTestCaseId\.value\s*=\s*caseId/)
  assert.match(caseListSource, /router\.replace\(\{\s*query\s*\}\)/)
})

test('emits close when the case detail dialog is closed by its title-bar control', () => {
  const caseFormSource = readFileSync(caseFormPath, 'utf8')
  const closeHandler = caseFormSource.match(/const handleClose = \(\) => \{[\s\S]*?\n\}/)

  assert.ok(closeHandler)
  assert.match(closeHandler[0], /emit\('close'\)/)
})

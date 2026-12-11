import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const source = path => readFileSync(new URL(path, import.meta.url), 'utf8')

test('admin navigation exposes project-scoped case type management', () => {
  const router = source('../src/router/index.js')
  const sidebar = source('../src/components/Sidebar/index.vue')
  const page = source('../src/views/projects/CaseTypeList.vue')
  assert.match(router, /path: 'case-types'[\s\S]*?requiresAdmin: true/)
  assert.match(sidebar, /path: '\/case-types', title: '用例类型管理'/)
  assert.match(page, /getCaseTypes\(selected\)/)
  assert.match(page, /setDefaultCaseType\(row\.id\)/)
})

test('forms, filters and history import load the selected project types', () => {
  const form = source('../src/views/testcases/TestCaseForm.vue')
  const list = source('../src/views/testcases/TestCaseList.vue')
  assert.match(form, /getCaseTypes\(projectId\)/)
  assert.match(form, /defaultCaseType\(caseTypes\.value\)/)
  assert.match(list, /getCaseTypes\(projectId\)/)
  assert.match(list, /const projectId = importHistoryForm\.sourceProject[\s\S]*?getCaseTypes\(projectId\)/)
  assert.match(list, /:disabled="!selectedProjectId"/)
  assert.doesNotMatch(list, /testCaseTypeOptions/)
})

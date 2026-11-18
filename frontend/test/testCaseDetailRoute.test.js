import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const routerPath = fileURLToPath(new URL('../src/router/index.js', import.meta.url))
const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))
const listPath = fileURLToPath(new URL('../src/views/testcases/TestCaseList.vue', import.meta.url))

test('uses a dedicated detail container instead of mounting the dialog directly as a route', () => {
  const routerSource = readFileSync(routerPath, 'utf8')
  const detailRoute = routerSource.match(/path:\s*'testcases\/:id'([\s\S]*?)\n\s*},/)

  assert.match(routerSource, /import TestCaseDetail from '..\/views\/testcases\/TestCaseDetail\.vue'/)
  assert.ok(detailRoute)
  assert.match(detailRoute[0], /component:\s*TestCaseDetail/)
  assert.doesNotMatch(detailRoute[0], /visible:\s*true/)
})

test('loads the current case when the dialog opens or its case ID changes', () => {
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(formSource, /watch\(\[\(\) => props\.visible, \(\) => props\.testCaseId\]/)
  assert.match(formSource, /\{ immediate: true \}\)/)
})

test('list detail navigation uses the applied list scope and keeps other detail entrances unchanged', () => {
  const listSource = readFileSync(listPath, 'utf8')
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(listSource, /:navigation="caseNavigation"/)
  assert.match(listSource, /@navigate="navigateDetail"/)
  assert.match(listSource, /getAdjacentCase\(scope, formTestCaseId\.value, direction/)
  assert.match(formSource, /v-if="isViewMode && navigation"/)
  assert.match(formSource, /@click="emit\('navigate', -1\)"/)
  assert.match(formSource, /@click="emit\('navigate', 1\)"/)
})

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const routerPath = fileURLToPath(new URL('../src/router/index.js', import.meta.url))
const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))

test('uses a dedicated detail container instead of mounting the dialog directly as a route', () => {
  const routerSource = readFileSync(routerPath, 'utf8')
  const detailRoute = routerSource.match(/path:\s*'testcases\/:id'([\s\S]*?)\n\s*},/)

  assert.match(routerSource, /import TestCaseDetail from '..\/views\/testcases\/TestCaseDetail\.vue'/)
  assert.ok(detailRoute)
  assert.match(detailRoute[0], /component:\s*TestCaseDetail/)
  assert.doesNotMatch(detailRoute[0], /visible:\s*true/)
})

test('loads a test case when the detail dialog is initially visible', () => {
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(formSource, /watch\(\(\)\s*=>\s*props\.visible,[\s\S]*?\{\s*immediate:\s*true\s*\}\s*\)/)
})

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))
const widgetPath = fileURLToPath(new URL('../src/components/AiChatWidget.vue', import.meta.url))

test('the global composer is available without a test case focus', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /:disabled="isReplying"/)
  assert.match(source, /:disabled="isReplying \|\| !draft\.trim\(\)"/)
  assert.match(source, /sendMessage\(\)/)
  assert.match(source, /clearFocus\(\)/)
  assert.doesNotMatch(source, /!hasContext|hasContext \?/)
})

test('test case form provides an optional identifier-only assistant focus and clears it through its lifecycle', () => {
  const source = readFileSync(formPath, 'utf8')

  assert.match(source, /useAiAssistantFocus/)
  assert.match(source, /v-if="isExistingTestCase"/)
  assert.match(source, /AI 智能体焦点/)
  assert.match(source, /以当前用例为焦点/)
  assert.match(source, /只传用例编号、AI 仍可做全局查询/)
  assert.match(source, /@change="handleAiFocusChange"/)
  assert.match(source, /setTestCaseFocus\(props\.testCaseId\)/)
  assert.match(source, /clearFocus\(\)/)
  assert.match(source, /const handleCancel[\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /const handleClose[\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /watch\(\(\) => props\.visible[\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /watch\(\[\(\) => props\.testCaseId, \(\) => props\.mode\][\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /onUnmounted\(clearFocus\)/)
  assert.doesNotMatch(source, /useAiTestCaseContext|setActiveTestCase|clearActiveTestCase|aiContextEnabled/)
})

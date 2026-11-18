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

test('keeps streamed progress live and preserves safe read-only rendering boundaries', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /aria-live="polite"/)
  assert.match(source, /replyStage \|\| 'AI 正在思考…'/)
  assert.match(source, /v-if="message\.role === 'assistant'"[\s\S]*v-html="renderAiAssistantMarkdown\(message\.content\)"/)
  assert.match(source, /v-else class="chat-message-content">\{\{ message\.content \}\}/)
  assert.match(source, /<p>\{\{ message\.basis \}\}<\/p>/)
  assert.match(source, /\{\{ item\.source\.label \}\}/)
})

test('quick question handler only fills draft and focuses input while idle', () => {
  const source = readFileSync(widgetPath, 'utf8')

  const handler = source.match(/const fillQuickQuestion[\s\S]*?\n\}/)?.[0] || ''
  assert.match(handler, /const fillQuickQuestion = async \(question\) => \{[\s\S]*?if \(!isReplying\.value && typeof question === 'string'\)[\s\S]*?draft\.value = question[\s\S]*?await focusInput\(\)/)
  assert.doesNotMatch(handler, /sendMessage\(\)/)
})

test('labels the global assistant composer and exposes focus scope in the switch label', () => {
  const widgetSource = readFileSync(widgetPath, 'utf8')
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(widgetSource, /<el-input[\s\S]*?aria-label="向 AI 智能体提问"/)
  assert.match(formSource, /<p>开启后只传用例编号、AI 仍可做全局查询/)
  assert.match(formSource, /<el-switch[\s\S]*?aria-label="以当前用例为 AI 焦点（仅传用例编号）"/)
  assert.doesNotMatch(formSource, /aria-describedby/)
})

test('test case form provides an optional identifier-only assistant focus and clears it through its lifecycle', () => {
  const source = readFileSync(formPath, 'utf8')

  assert.match(source, /useAiAssistantFocus/)
  assert.match(source, /normalizeAiAssistantId/)
  assert.match(source, /v-if="isExistingTestCase"/)
  assert.match(source, /AI 智能体焦点/)
  assert.match(source, /以当前用例为焦点/)
  assert.match(source, /只传用例编号、AI 仍可做全局查询/)
  assert.match(source, /@change="handleAiFocusChange"/)
  assert.match(source, /setTestCaseFocus\(props\.testCaseId\)/)
  assert.match(source, /clearFocus\(\)/)
  assert.match(source, /const handleCancel[\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /const handleClose[\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /watch\(\[\(\) => props\.visible, \(\) => props\.testCaseId\][\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /watch\(\[\(\) => props\.testCaseId, \(\) => props\.mode\][\s\S]*?clearAiFocus\(\)/)
  assert.match(source, /onUnmounted\(clearFocus\)/)
  assert.doesNotMatch(source, /useAiTestCaseContext|setActiveTestCase|clearActiveTestCase|aiContextEnabled/)
})

test('synchronously turns off the local focus switch when its shared focus is cleared or no longer matches', () => {
  const source = readFileSync(formPath, 'utf8')

  assert.match(source, /const \{ activeFocus, setTestCaseFocus, clearFocus \} = useAiAssistantFocus\(\)/)
  assert.match(source, /const activeFocusMatchesCurrentTestCase = \(\) =>/)
  assert.match(source, /normalizeAiAssistantId\(props\.testCaseId\)/)
  assert.match(source, /normalizeAiAssistantId\(activeFocus\.value\?\.id\)/)
  assert.match(source, /aiFocusEnabled\.value = activeFocusMatchesCurrentTestCase\(\)/)
  assert.match(source, /watch\(activeFocus,[\s\S]*?\{ flush: 'sync' \}\)/)
  assert.match(source, /watch\(\[\(\) => props\.testCaseId, \(\) => props\.mode\],[\s\S]*?\{ flush: 'sync' \}\)/)
  assert.doesNotMatch(source, /Number\(props\.testCaseId\)|Number\(activeFocus\.value\?\.id\)/)
})

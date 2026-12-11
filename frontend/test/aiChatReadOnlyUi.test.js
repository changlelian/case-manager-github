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

test('labels the global assistant composer', () => {
  const source = readFileSync(widgetPath, 'utf8')
  assert.match(source, /<el-input[\s\S]*?aria-label="向 AI 智能体提问"/)
})

test('test case detail and edit dialogs have no assistant focus setting', () => {
  const source = readFileSync(formPath, 'utf8')
  assert.equal(/AI 智能体焦点|以当前用例为焦点|useAiAssistantFocus/.test(source), false)
})

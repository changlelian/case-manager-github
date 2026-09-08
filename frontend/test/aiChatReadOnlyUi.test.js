import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const widgetPath = fileURLToPath(new URL('../src/components/AiChatWidget.vue', import.meta.url))
const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))
const apiPath = fileURLToPath(new URL('../src/api/aiChat.js', import.meta.url))

test('uses the real read-only chat client and retains keyboard and no-context guidance', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /useAiChatConversation/)
  assert.match(source, /askAiChat/)
  assert.match(source, /useAiTestCaseContext/)
  assert.match(source, /请在测试用例查看或编辑窗口开启引用当前用例/)
  assert.match(source, /AI 服务尚未配置/)
  assert.match(source, /前往模型管理/)
  assert.match(source, /router\.push\('\/settings\/ai-models'\)/)
  assert.match(source, /retryLastMessage\(\{\s*testCaseId:\s*activeTestCaseId\.value\s*\}\)/)
  assert.match(source, /useAiChatConversation\(\{\s*ask:\s*askAiChat,\s*activeTestCaseId\s*\}\)/)
  assert.match(source, /event\.isComposing/)
  assert.match(source, /event\.key !== 'Enter'/)
  assert.match(source, /event\.key === 'Escape'/)
  assert.match(source, /window\.addEventListener\('keydown', handleKeydown\)/)
  assert.doesNotMatch(source, /useAiChatDemo|本地演示回复|DEMO_AI_REPLY/)
})

test('offers only the four approved test case fields and sends their names', () => {
  const source = readFileSync(widgetPath, 'utf8')

  for (const field of ['preconditions', 'steps', 'test_data', 'expected']) {
    assert.match(source, new RegExp(`value="${field}"`))
  }
  assert.match(source, /已选择\s*\{\{\s*selectedContextFields\.length\s*\}\}\s*个字段/)
  assert.match(source, /contextFields:\s*selectedContextFields\.value/)
  assert.doesNotMatch(source, /插入|替换|写回|保存到用例/)
})

test('keeps only an existing open test case id in the shared context and clears it on close', () => {
  const source = readFileSync(formPath, 'utf8')

  assert.match(source, /useAiTestCaseContext/)
  assert.match(source, /引用当前用例/)
  assert.match(source, /v-if="isExistingTestCase"/)
  assert.match(source, /@change="handleAiContextChange"/)
  assert.match(source, /setActiveTestCase\(props\.testCaseId\)/)
  assert.match(source, /clearActiveTestCase\(\)/)
  assert.match(source, /onUnmounted\(clearActiveTestCase\)/)
})

test('posts exactly the chat contract to the AI endpoint', () => {
  const source = readFileSync(apiPath, 'utf8')

  assert.match(source, /api\.post\('ai\/chat\/'/)
  assert.match(source, /test_case_id/)
  assert.match(source, /question/)
  assert.match(source, /context_fields/)
  assert.match(source, /timeout:\s*125000/)
  assert.doesNotMatch(source, /preconditions|test_data|expected|steps/)
})

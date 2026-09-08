import assert from 'node:assert/strict'
import test from 'node:test'

import { useAiChatConversation } from '../src/composables/useAiChatConversation.js'
import { useAiTestCaseContext } from '../src/composables/useAiTestCaseContext.js'

test('shares only the active existing test case identifier and can clear it', () => {
  const firstConsumer = useAiTestCaseContext()
  const secondConsumer = useAiTestCaseContext()

  firstConsumer.clearActiveTestCase()
  firstConsumer.setActiveTestCase(42)
  assert.equal(secondConsumer.activeTestCaseId.value, 42)
  assert.deepEqual(Object.keys(secondConsumer), [
    'activeTestCaseId',
    'setActiveTestCase',
    'clearActiveTestCase',
  ])

  secondConsumer.clearActiveTestCase()
  assert.equal(firstConsumer.activeTestCaseId.value, null)
})

test('submits only the test case id, question, and selected context field names', async () => {
  let requestPayload
  const chat = useAiChatConversation({
    ask: async (payload) => {
      requestPayload = payload
      return {
        answer: '请补充异常路径的断言。',
        context_fields: ['steps', 'expected'],
      }
    },
  })
  chat.draft.value = '这条用例还需要补充什么？'

  const sent = await chat.sendMessage({
    testCaseId: 42,
    contextFields: ['steps', 'expected'],
  })

  assert.equal(sent, true)
  assert.deepEqual(requestPayload, {
    test_case_id: 42,
    question: '这条用例还需要补充什么？',
    context_fields: ['steps', 'expected'],
  })
  assert.equal(Object.keys(requestPayload).length, 3)
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '这条用例还需要补充什么？' },
    {
      role: 'assistant',
      content: '请补充异常路径的断言。',
      contextFields: ['steps', 'expected'],
    },
  ])
})

test('exposes pending state and blocks a second request until the first one finishes', async () => {
  let resolveRequest
  const chat = useAiChatConversation({
    ask: () => new Promise((resolve) => {
      resolveRequest = resolve
    }),
  })
  chat.draft.value = '请检查步骤是否完整'

  const firstRequest = chat.sendMessage({ testCaseId: 7, contextFields: ['steps'] })

  assert.equal(chat.isReplying.value, true)
  assert.equal(await chat.sendMessage({ testCaseId: 7, contextFields: ['steps'] }), false)

  resolveRequest({ answer: '步骤完整。', context_fields: ['steps'] })
  assert.equal(await firstRequest, true)
  assert.equal(chat.isReplying.value, false)
})

test('does not submit blank questions or requests without an existing test case', async () => {
  let requests = 0
  const chat = useAiChatConversation({
    ask: async () => {
      requests += 1
      return { answer: '不应调用', context_fields: [] }
    },
  })

  chat.draft.value = '   '
  assert.equal(await chat.sendMessage({ testCaseId: 7, contextFields: ['steps'] }), false)

  chat.draft.value = '检查这个用例'
  assert.equal(await chat.sendMessage({ testCaseId: null, contextFields: ['steps'] }), false)
  assert.equal(requests, 0)
  assert.equal(chat.messages.value.length, 0)
})

test('turns a missing model configuration into a safe retryable message', async () => {
  const chat = useAiChatConversation({
    ask: async () => Promise.reject({ response: { data: { code: 'ai_model_not_configured' } } }),
  })
  chat.draft.value = '请给出改进建议'

  assert.equal(await chat.sendMessage({ testCaseId: 7, contextFields: ['expected'] }), false)
  assert.equal(chat.lastErrorCode.value, 'ai_model_not_configured')
  assert.equal(chat.lastError.value, 'AI 服务尚未配置')
  assert.equal(chat.canRetry.value, true)
})

test('maps timeout and permission failures to safe messages without exposing server details', async () => {
  const timeoutChat = useAiChatConversation({
    ask: async () => Promise.reject({ response: { data: { code: 'ai_provider_timeout', detail: 'http://provider/key-secret' } } }),
  })
  timeoutChat.draft.value = '请分析执行步骤'

  assert.equal(await timeoutChat.sendMessage({ testCaseId: 7, contextFields: ['steps'] }), false)
  assert.equal(timeoutChat.lastError.value, 'AI 服务响应超时，请稍后重试')
  assert.doesNotMatch(timeoutChat.lastError.value, /provider|secret|http/i)

  const forbiddenChat = useAiChatConversation({
    ask: async () => Promise.reject({ response: { status: 403, data: { detail: 'case secret' } } }),
  })
  forbiddenChat.draft.value = '请分析执行步骤'

  assert.equal(await forbiddenChat.sendMessage({ testCaseId: 7, contextFields: ['steps'] }), false)
  assert.equal(forbiddenChat.lastError.value, '暂时无法完成本次问答，请稍后重试')
  assert.doesNotMatch(forbiddenChat.lastError.value, /secret/i)
})

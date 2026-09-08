import assert from 'node:assert/strict'
import test from 'node:test'
import { nextTick, ref } from 'vue'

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

test('invalidates a timeout retry when the active test case is closed', async () => {
  const activeTestCaseId = ref(42)
  let requestCount = 0
  const chat = useAiChatConversation({
    activeTestCaseId,
    ask: async () => {
      requestCount += 1
      throw { response: { data: { code: 'ai_provider_timeout' } } }
    },
  })
  chat.draft.value = '检查超时重试'

  assert.equal(await chat.sendMessage({ testCaseId: 42, contextFields: ['steps'] }), false)
  assert.equal(chat.canRetry.value, true)

  activeTestCaseId.value = null
  await nextTick()

  assert.equal(chat.canRetry.value, false)
  assert.equal(chat.lastError.value, '')
  assert.equal(await chat.retryLastMessage({ testCaseId: null }), false)
  assert.equal(requestCount, 1)
})

test('does not retry a case 42 request after the active test case changes to case 99', async () => {
  const activeTestCaseId = ref(42)
  const submittedCaseIds = []
  const chat = useAiChatConversation({
    activeTestCaseId,
    ask: async (payload) => {
      submittedCaseIds.push(payload.test_case_id)
      throw { response: { data: { code: 'ai_provider_timeout' } } }
    },
  })
  chat.draft.value = '检查旧用例'

  assert.equal(await chat.sendMessage({ testCaseId: 42, contextFields: ['steps'] }), false)
  activeTestCaseId.value = 99
  await nextTick()

  assert.equal(await chat.retryLastMessage({ testCaseId: 99 }), false)
  assert.deepEqual(submittedCaseIds, [42])
  assert.equal(chat.messages.value.length, 0)
})

test('drops an old pending answer or error after its context is cleared', async () => {
  const activeTestCaseId = ref(42)
  let resolveAnswer
  const successfulChat = useAiChatConversation({
    activeTestCaseId,
    ask: () => new Promise((resolve) => {
      resolveAnswer = resolve
    }),
  })
  successfulChat.draft.value = '等待旧用例回答'
  const pendingAnswer = successfulChat.sendMessage({ testCaseId: 42, contextFields: ['steps'] })

  activeTestCaseId.value = null
  await nextTick()
  resolveAnswer({ answer: '这是旧用例的回答', context_fields: ['steps'] })

  assert.equal(await pendingAnswer, false)
  assert.equal(successfulChat.isReplying.value, false)
  assert.deepEqual(successfulChat.messages.value, [])
  assert.equal(successfulChat.lastError.value, '')

  activeTestCaseId.value = 42
  let rejectAnswer
  const failingChat = useAiChatConversation({
    activeTestCaseId,
    ask: () => new Promise((resolve, reject) => {
      rejectAnswer = reject
    }),
  })
  failingChat.draft.value = '等待旧用例失败'
  const pendingError = failingChat.sendMessage({ testCaseId: 42, contextFields: ['expected'] })

  activeTestCaseId.value = 99
  await nextTick()
  rejectAnswer({ response: { data: { code: 'ai_provider_timeout' } } })

  assert.equal(await pendingError, false)
  assert.deepEqual(failingChat.messages.value, [])
  assert.equal(failingChat.lastError.value, '')
  assert.equal(failingChat.canRetry.value, false)
})

test('retries a timeout while the same test case remains active', async () => {
  const activeTestCaseId = ref(42)
  let requestCount = 0
  const chat = useAiChatConversation({
    activeTestCaseId,
    ask: async () => {
      requestCount += 1
      if (requestCount === 1) {
        throw { response: { data: { code: 'ai_provider_timeout' } } }
      }
      return { answer: '可以补充边界值。', context_fields: ['steps'] }
    },
  })
  chat.draft.value = '请重试'

  assert.equal(await chat.sendMessage({ testCaseId: 42, contextFields: ['steps'] }), false)
  assert.equal(await chat.retryLastMessage({ testCaseId: 42 }), true)
  assert.equal(requestCount, 2)
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '请重试' },
    { role: 'assistant', content: '可以补充边界值。', contextFields: ['steps'] },
  ])
})

test('synchronously invalidates an old retry when case 42 closes and reopens in the same tick', async () => {
  const activeTestCaseId = ref(42)
  let requestCount = 0
  const chat = useAiChatConversation({
    activeTestCaseId,
    ask: async () => {
      requestCount += 1
      throw { response: { data: { code: 'ai_provider_timeout' } } }
    },
  })
  chat.draft.value = '同 tick 重开后不应重试旧请求'

  assert.equal(await chat.sendMessage({ testCaseId: 42, contextFields: ['steps'] }), false)
  activeTestCaseId.value = null
  activeTestCaseId.value = 42

  assert.equal(chat.canRetry.value, false)
  assert.equal(chat.lastError.value, '')
  assert.deepEqual(chat.messages.value, [])
  assert.equal(await chat.retryLastMessage({ testCaseId: 42 }), false)
  assert.equal(requestCount, 1)
})

test('synchronously drops old pending outcomes when case 42 closes and reopens in the same tick', async () => {
  const successfulContext = ref(42)
  let resolveAnswer
  const successfulChat = useAiChatConversation({
    activeTestCaseId: successfulContext,
    ask: () => new Promise((resolve) => {
      resolveAnswer = resolve
    }),
  })
  successfulChat.draft.value = '旧回答不应跨过同步边界'
  const pendingAnswer = successfulChat.sendMessage({ testCaseId: 42, contextFields: ['steps'] })

  successfulContext.value = null
  successfulContext.value = 42
  resolveAnswer({ answer: '旧回答', context_fields: ['steps'] })

  assert.equal(await pendingAnswer, false)
  assert.deepEqual(successfulChat.messages.value, [])
  assert.equal(successfulChat.lastError.value, '')

  const failingContext = ref(42)
  let rejectAnswer
  const failingChat = useAiChatConversation({
    activeTestCaseId: failingContext,
    ask: () => new Promise((resolve, reject) => {
      rejectAnswer = reject
    }),
  })
  failingChat.draft.value = '旧错误不应跨过同步边界'
  const pendingError = failingChat.sendMessage({ testCaseId: 42, contextFields: ['expected'] })

  failingContext.value = null
  failingContext.value = 42
  rejectAnswer({ response: { data: { code: 'ai_provider_timeout' } } })

  assert.equal(await pendingError, false)
  assert.deepEqual(failingChat.messages.value, [])
  assert.equal(failingChat.lastError.value, '')
  assert.equal(failingChat.canRetry.value, false)
})

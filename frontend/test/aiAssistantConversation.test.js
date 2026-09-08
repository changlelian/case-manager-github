import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { ref } from 'vue'

import { useAiAssistantConversation } from '../src/composables/useAiAssistantConversation.js'
import { useAiAssistantFocus } from '../src/composables/useAiAssistantFocus.js'
import { getSourceRoute } from '../src/composables/aiAssistantSources.js'
import { createAiAssistantClient } from '../src/api/aiAssistant.js'

const apiPath = fileURLToPath(new URL('../src/api/aiAssistant.js', import.meta.url))

test('normalizes the singleton test case focus without accepting arbitrary context', () => {
  const firstConsumer = useAiAssistantFocus()
  const secondConsumer = useAiAssistantFocus()

  firstConsumer.clearFocus()
  firstConsumer.setTestCaseFocus('42')
  assert.deepEqual(secondConsumer.activeFocus.value, { kind: 'test_case', id: 42 })

  for (const invalidId of [true, false, 1.5, ' ', '-1', '1.0', '1e2', {}]) {
    secondConsumer.setTestCaseFocus(invalidId)
    assert.equal(firstConsumer.activeFocus.value, null)
  }
})

test('AI assistant client sends only a strictly normalized focus', async () => {
  const calls = []
  const ask = createAiAssistantClient((...args) => {
    calls.push(args)
    return Promise.resolve({ answer: 'ok' })
  })

  await ask({ question: '布尔值焦点不能发送', focus: { kind: 'test_case', id: true } })
  await ask({ question: '纯数字字符串可以发送', focus: { kind: 'test_case', id: '42' } })

  assert.deepEqual(calls, [
    ['ai/assistant/query/', { question: '布尔值焦点不能发送' }, { timeout: 125000 }],
    [
      'ai/assistant/query/',
      { question: '纯数字字符串可以发送', focus: { kind: 'test_case', id: 42 } },
      { timeout: 125000 },
    ],
  ])
})

test('submits a global question with exactly the question field', async () => {
  let requestPayload
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: async (payload) => {
      requestPayload = payload
      return { answer: '当前共有 12 条待执行用例。', basis: '按测试用例状态统计', sources: [] }
    },
  })
  chat.draft.value = '当前有多少待执行用例？'

  assert.equal(await chat.sendMessage(), true)
  assert.deepEqual(requestPayload, { question: '当前有多少待执行用例？' })
  assert.deepEqual(Object.keys(requestPayload), ['question'])
})

test('includes only a valid active focus and stores answer basis and sources', async () => {
  let requestPayload
  const chat = useAiAssistantConversation({
    activeFocus: ref({ kind: 'test_case', id: 42 }),
    ask: async (payload) => {
      requestPayload = payload
      return {
        answer: '该用例尚未执行。',
        basis: '测试用例 #42 的当前执行状态',
        sources: [{ kind: 'execution', id: 42, label: '用例 #42 执行状态' }],
      }
    },
  })
  chat.draft.value = '这个用例执行了吗？'

  assert.equal(await chat.sendMessage(), true)
  assert.deepEqual(requestPayload, {
    question: '这个用例执行了吗？',
    focus: { kind: 'test_case', id: 42 },
  })
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '这个用例执行了吗？' },
    {
      role: 'assistant',
      content: '该用例尚未执行。',
      basis: '测试用例 #42 的当前执行状态',
      sources: [{ kind: 'execution', id: 42, label: '用例 #42 执行状态' }],
    },
  ])
})

test('conversation ignores a boolean focus and boolean source identifier', async () => {
  let requestPayload
  const chat = useAiAssistantConversation({
    activeFocus: ref({ kind: 'test_case', id: true }),
    ask: async (payload) => {
      requestPayload = payload
      return {
        answer: '全局回答。',
        basis: '全局统计',
        sources: [{ kind: 'test_case', id: true, label: '无效来源' }],
      }
    },
  })
  chat.draft.value = '布尔焦点不会变成用例 #1 吗？'

  assert.equal(await chat.sendMessage(), true)
  assert.deepEqual(requestPayload, { question: '布尔焦点不会变成用例 #1 吗？' })
  assert.deepEqual(chat.messages.value.at(-1), {
    role: 'assistant',
    content: '全局回答。',
    basis: '全局统计',
    sources: [],
  })
})

test('does not submit blank questions and keeps a single request pending', async () => {
  let resolveRequest
  let requestCount = 0
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: () => {
      requestCount += 1
      return new Promise((resolve) => {
        resolveRequest = resolve
      })
    },
  })

  chat.draft.value = '   '
  assert.equal(await chat.sendMessage(), false)

  chat.draft.value = '请统计版本用例数'
  const firstRequest = chat.sendMessage()
  assert.equal(chat.isReplying.value, true)
  chat.draft.value = '第二个问题'
  assert.equal(await chat.sendMessage(), false)
  assert.equal(requestCount, 1)

  resolveRequest({ answer: '版本 A 有 8 条用例。', basis: '', sources: [] })
  assert.equal(await firstRequest, true)
  assert.equal(chat.isReplying.value, false)
})

test('shows a safe timeout message and retries the same global request', async () => {
  const payloads = []
  let requestCount = 0
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: async (payload) => {
      payloads.push(payload)
      requestCount += 1
      if (requestCount === 1) {
        throw { response: { data: { code: 'ai_provider_timeout', detail: 'https://provider.example/token-secret' } } }
      }
      return { answer: '稍后重试成功。', basis: '系统聚合统计', sources: [] }
    },
  })
  chat.draft.value = '请统计所有通过的用例'

  assert.equal(await chat.sendMessage(), false)
  assert.equal(chat.lastErrorCode.value, 'ai_provider_timeout')
  assert.equal(chat.lastError.value, 'AI 服务响应超时，请稍后重试')
  assert.doesNotMatch(chat.lastError.value, /provider|secret|https/i)
  assert.equal(chat.canRetry.value, true)

  assert.equal(await chat.retryLastMessage(), true)
  assert.deepEqual(payloads, [
    { question: '请统计所有通过的用例' },
    { question: '请统计所有通过的用例' },
  ])
})

test('maps model, provider, clarification, and unknown failures to safe messages', async () => {
  const cases = [
    ['ai_model_not_configured', 'AI 服务尚未配置'],
    ['ai_provider_error', 'AI 服务暂时不可用，请稍后重试'],
    ['ai_query_needs_clarification', '请补充查询范围或条件后再试'],
    ['permission_denied', '暂时无法完成本次问答，请稍后重试'],
  ]

  for (const [code, message] of cases) {
    const chat = useAiAssistantConversation({
      activeFocus: ref(null),
      ask: async () => Promise.reject({ response: { data: { code, detail: 'provider secret' } } }),
    })
    chat.draft.value = '安全错误提示'

    assert.equal(await chat.sendMessage(), false)
    assert.equal(chat.lastError.value, message)
    assert.doesNotMatch(chat.lastError.value, /provider|secret/i)
  }
})

test('drops pending results and retries synchronously when active focus changes', async () => {
  const activeFocus = ref({ kind: 'test_case', id: 42 })
  let resolveAnswer
  const pendingChat = useAiAssistantConversation({
    activeFocus,
    ask: () => new Promise((resolve) => {
      resolveAnswer = resolve
    }),
  })
  pendingChat.draft.value = '旧用例的执行情况'
  const pendingRequest = pendingChat.sendMessage()

  activeFocus.value = { kind: 'test_case', id: 99 }
  resolveAnswer({ answer: '旧回答', basis: '旧依据', sources: [] })

  assert.equal(await pendingRequest, false)
  assert.deepEqual(pendingChat.messages.value, [])
  assert.equal(pendingChat.lastError.value, '')
  assert.equal(pendingChat.isReplying.value, false)

  let retryCount = 0
  const retryChat = useAiAssistantConversation({
    activeFocus,
    ask: async () => {
      retryCount += 1
      throw { response: { data: { code: 'ai_provider_timeout' } } }
    },
  })
  retryChat.draft.value = '用例 #99 的状态'
  assert.equal(await retryChat.sendMessage(), false)
  assert.equal(retryChat.canRetry.value, true)

  activeFocus.value = { kind: 'test_case', id: 100 }
  assert.equal(retryChat.canRetry.value, false)
  assert.equal(await retryChat.retryLastMessage(), false)
  assert.equal(retryCount, 1)
})

test('closing clears in-memory chat and invalidates a pending request without clearing focus', async () => {
  const activeFocus = ref({ kind: 'test_case', id: 42 })
  let resolveAnswer
  const chat = useAiAssistantConversation({
    activeFocus,
    ask: () => new Promise((resolve) => {
      resolveAnswer = resolve
    }),
  })
  chat.openChat()
  chat.draft.value = '关闭后不应显示这个回答'
  const pendingRequest = chat.sendMessage()

  chat.closeChat()
  assert.equal(chat.isOpen.value, false)
  assert.equal(chat.draft.value, '')
  assert.deepEqual(chat.messages.value, [])
  assert.equal(chat.lastError.value, '')
  assert.equal(chat.canRetry.value, false)
  assert.deepEqual(activeFocus.value, { kind: 'test_case', id: 42 })

  resolveAnswer({ answer: '旧回答', basis: '旧依据', sources: [] })
  assert.equal(await pendingRequest, false)
  assert.deepEqual(chat.messages.value, [])
})

test('minimizing clears in-memory chat and invalidates a pending request', async () => {
  let resolveAnswer
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: () => new Promise((resolve) => {
      resolveAnswer = resolve
    }),
  })
  chat.openChat()
  chat.draft.value = '最小化后不应显示这个回答'
  const pendingRequest = chat.sendMessage()

  chat.minimizeChat()
  resolveAnswer({ answer: '旧回答', basis: '', sources: [] })

  assert.equal(chat.isOpen.value, false)
  assert.equal(await pendingRequest, false)
  assert.deepEqual(chat.messages.value, [])
})

test('maps only known source records to permission-safe application routes', () => {
  assert.deepEqual(getSourceRoute({ kind: 'test_case', id: 42 }, 'tester'), {
    name: 'TestCaseDetail', params: { id: 42 },
  })
  assert.deepEqual(getSourceRoute({ kind: 'execution', id: 42 }, 'tester'), {
    name: 'TestCaseDetail', params: { id: 42 },
  })
  assert.deepEqual(getSourceRoute({ kind: 'project', id: 3 }, 'tester'), {
    name: 'ProjectTestCaseList', params: { projectId: 3 },
  })
  assert.deepEqual(getSourceRoute({ kind: 'version', id: 7 }, 'tester'), { name: 'TestCaseVersionList' })
  assert.deepEqual(getSourceRoute({ kind: 'activity_log', id: 8 }, 'tester'), { name: 'Dashboard' })
  assert.equal(getSourceRoute({ kind: 'user', id: 2 }, 'tester'), null)
  assert.equal(getSourceRoute({ kind: 'notification_setting', id: 2 }, 'tester'), null)
  assert.equal(getSourceRoute({ kind: 'ai_model', id: 2 }, 'tester'), null)
  assert.deepEqual(getSourceRoute({ kind: 'user', id: 2 }, 'admin'), { name: 'UserList' })
  assert.deepEqual(getSourceRoute({ kind: 'notification_setting', id: 2 }, 'admin'), { name: 'NotificationSettings' })
  assert.deepEqual(getSourceRoute({ kind: 'ai_model', id: 2 }, 'admin'), {
    name: 'AiModelEdit', params: { id: 2 },
  })
  assert.equal(getSourceRoute({ kind: 'unknown', id: 2 }, 'admin'), null)
  assert.equal(getSourceRoute({ kind: 'test_case', id: 0 }, 'admin'), null)
  assert.equal(getSourceRoute({ kind: 'test_case', id: true }, 'admin'), null)
  assert.deepEqual(getSourceRoute({ kind: 'test_case', id: '42' }, 'admin'), {
    name: 'TestCaseDetail', params: { id: 42 },
  })
})

test('AI assistant client uses only the global endpoint and whitelisted request fields', async () => {
  const source = await readFile(apiPath, 'utf8')

  assert.match(source, /return post\(\s*['"]ai\/assistant\/query\/['"]\s*,\s*payload\s*,\s*\{\s*timeout:\s*125000\s*}\s*\)/)
  assert.match(source, /const normalizeFocus = \(focus\) =>/)
  assert.match(source, /const payload = normalizedFocus \? \{ question, focus: normalizedFocus \} : \{ question \}/)
  assert.doesNotMatch(source, /test_case_id|context_fields|page_text|pageText|document\.body|innerText/)
})

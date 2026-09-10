import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { nextTick, ref, watch } from 'vue'

import { useAiAssistantConversation } from '../src/composables/useAiAssistantConversation.js'
import { useAiAssistantFocus } from '../src/composables/useAiAssistantFocus.js'
import { getSourceRoute } from '../src/composables/aiAssistantSources.js'
import { askAiAssistantStream, createAiAssistantClient } from '../src/api/aiAssistant.js'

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
  await ask({
    question: '只发送受限上下文',
    conversation_context: {
      summary: '已确认项目 A 与版本 V1。',
      recent_messages: [
        { role: 'user', content: '先查询项目 A。', sources: [{ id: 1 }] },
        { role: 'assistant', content: '已确认范围。', basis: '不应发送' },
        { role: 'system', content: '不应发送' },
        { role: 'assistant', content: '   ' },
      ],
      pageText: 'must not send',
    },
  })

  assert.deepEqual(calls, [
    ['ai/assistant/query/', { question: '布尔值焦点不能发送' }, { timeout: 125000 }],
    [
      'ai/assistant/query/',
      { question: '纯数字字符串可以发送', focus: { kind: 'test_case', id: 42 } },
      { timeout: 125000 },
    ],
    [
      'ai/assistant/query/',
      {
        question: '只发送受限上下文',
        conversation_context: {
          summary: '已确认项目 A 与版本 V1。',
          recent_messages: [
            { role: 'user', content: '先查询项目 A。' },
            { role: 'assistant', content: '已确认范围。' },
          ],
        },
      },
      { timeout: 125000 },
    ],
  ])
})

test('stream client whitelists payload and auth, parses split UTF-8 SSE frames', async () => {
  const originalFetch = globalThis.fetch
  const originalLocalStorage = globalThis.localStorage
  const encoder = new TextEncoder()
  const text = 'event: status\r\ndata: {"phase":"answering"}\r\n\r\nevent: metadata\r\ndata: {"basis":"统计依据","sources":[]}\r\n\r\nevent: chunk\r\ndata: {"text":"你好，世界"}\r\n\r\nevent: complete\r\ndata: {}\r\n\r\n'
  const bytes = encoder.encode(text)
  const calls = []
  const events = []

  globalThis.localStorage = { getItem: (key) => key === 'token' ? 'secret-token' : null }
  globalThis.fetch = async (...args) => {
    calls.push(args)
    let offset = 0
    return {
      ok: true,
      headers: { get: () => 'text/event-stream; charset=utf-8' },
      body: {
        getReader: () => ({
          read: async () => {
            if (offset >= bytes.length) return { done: true }
            const next = bytes.slice(offset, offset + 5)
            offset += 5
            return { done: false, value: next }
          },
        }),
      },
    }
  }

  try {
    await askAiAssistantStream(
      {
        question: '请问测试用例情况',
        focus: { kind: 'test_case', id: '42' },
        pageText: 'must not send',
        conversation_context: {
          summary: '已确认项目 A。',
          recent_messages: [
            { role: 'user', content: '先看项目 A。', pageText: 'must not send' },
            { role: 'assistant', content: '已确认。', sources: [{ id: 1 }] },
          ],
        },
      },
      {
        onStatus: (stage) => events.push(['status', stage]),
        onMetadata: (payload) => events.push(['metadata', payload]),
        onChunk: (text) => events.push(['chunk', text]),
      },
    )
  } finally {
    globalThis.fetch = originalFetch
    globalThis.localStorage = originalLocalStorage
  }

  assert.deepEqual(calls, [[
    '/api/ai/assistant/stream/',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer secret-token' },
      body: JSON.stringify({
        question: '请问测试用例情况',
        focus: { kind: 'test_case', id: 42 },
        conversation_context: {
          summary: '已确认项目 A。',
          recent_messages: [
            { role: 'user', content: '先看项目 A。' },
            { role: 'assistant', content: '已确认。' },
          ],
        },
      }),
      signal: undefined,
    },
  ]])
  assert.deepEqual(events, [
    ['status', 'answering'],
    ['metadata', { basis: '统计依据', sources: [] }],
    ['chunk', '你好，世界'],
  ])
})

test('AI assistant JSON client forwards an optional abort signal without changing its default config', async () => {
  const calls = []
  const controller = new AbortController()
  const ask = createAiAssistantClient((...args) => {
    calls.push(args)
    return Promise.resolve({ answer: 'ok' })
  })

  await ask({ question: '可取消的 JSON 请求' }, { signal: controller.signal })

  assert.deepEqual(calls, [[
    'ai/assistant/query/',
    { question: '可取消的 JSON 请求' },
    { timeout: 125000, signal: controller.signal },
  ]])
})

test('stream client falls back to JSON response when event streams are unavailable', async () => {
  const originalFetch = globalThis.fetch
  const originalLocalStorage = globalThis.localStorage
  const originalReadableStream = globalThis.ReadableStream
  const events = []

  globalThis.localStorage = { getItem: () => null }
  globalThis.fetch = async () => ({ ok: true, headers: { get: () => 'application/json' } })
  globalThis.ReadableStream = class ReadableStream {}

  try {
    const response = await askAiAssistantStream(
      { question: '备用请求' },
      {
        onMetadata: (payload) => events.push(['metadata', payload]),
        onChunk: (text) => events.push(['chunk', text]),
      },
      undefined,
      async () => ({ answer: 'JSON 回答', basis: 'JSON 依据', sources: [{ kind: 'test_case', id: 1, label: '用例' }] }),
    )
    assert.deepEqual(response, { answer: 'JSON 回答', basis: 'JSON 依据', sources: [{ kind: 'test_case', id: 1, label: '用例' }] })
  } finally {
    globalThis.fetch = originalFetch
    globalThis.localStorage = originalLocalStorage
    globalThis.ReadableStream = originalReadableStream
  }

  assert.deepEqual(events, [
    ['metadata', { basis: 'JSON 依据', sources: [{ kind: 'test_case', id: 1, label: '用例' }] }],
    ['chunk', 'JSON 回答'],
  ])
})

test('JSON fallback exposes only a safe error code', async () => {
  const originalFetch = globalThis.fetch
  globalThis.fetch = async () => ({ ok: true, headers: { get: () => 'application/json' } })

  try {
    await assert.rejects(
      askAiAssistantStream(
        { question: '备用失败' },
        {},
        undefined,
        async () => {
          throw {
            response: { data: { code: 'ai_provider_timeout', detail: 'SECRET' } },
            message: 'provider message',
            detail: 'SECRET',
          }
        },
      ),
      (error) => {
        assert.deepEqual(error, { code: 'ai_provider_timeout' })
        assert.equal('detail' in error, false)
        assert.equal('message' in error, false)
        assert.equal('response' in error, false)
        return true
      },
    )
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('stream client preserves an identifiable abort when fetch uses a generic error', async () => {
  const originalFetch = globalThis.fetch
  const controller = new AbortController()
  globalThis.fetch = (_url, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(new TypeError('request interrupted')))
  })

  try {
    const pending = askAiAssistantStream({ question: '取消请求' }, {}, controller.signal)
    controller.abort()
    await assert.rejects(pending, (error) => error?.name === 'AbortError')
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('stream client rejects a chunked stream that reaches EOF before complete', async () => {
  const originalFetch = globalThis.fetch
  const encoder = new TextEncoder()
  let reads = 0
  globalThis.fetch = async () => ({
    ok: true,
    headers: { get: () => 'text/event-stream' },
    body: { getReader: () => ({
      read: async () => reads++ === 0
        ? { done: false, value: encoder.encode('event: chunk\ndata: {"text":"不完整回答"}\n\n') }
        : { done: true },
    }) },
  })

  try {
    await assert.rejects(
      askAiAssistantStream({ question: 'EOF 失败' }),
      (error) => {
        assert.deepEqual(error, { code: 'ai_provider_error' })
        return true
      },
    )
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('stream client rejects a malformed complete event at EOF', async () => {
  const originalFetch = globalThis.fetch
  const encoder = new TextEncoder()
  let reads = 0
  globalThis.fetch = async () => ({
    ok: true,
    headers: { get: () => 'text/event-stream' },
    body: { getReader: () => ({
      read: async () => reads++ === 0
        ? { done: false, value: encoder.encode('event: complete\ndata: {not-json}\n\n') }
        : { done: true },
    }) },
  })

  try {
    await assert.rejects(
      askAiAssistantStream({ question: '坏 complete' }),
      (error) => {
        assert.deepEqual(error, { code: 'ai_provider_error' })
        return true
      },
    )
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('stream reader cancels and releases its lock for every terminal outcome', async () => {
  const originalFetch = globalThis.fetch
  const encoder = new TextEncoder()
  const cases = [
    { frame: 'event: complete\ndata: {}\n\n', handlers: {}, expected: undefined },
    { frame: 'event: error\ndata: {"code":"ai_provider_timeout"}\n\n', handlers: {}, expected: { code: 'ai_provider_timeout' } },
    { frame: 'event: chunk\ndata: {"text":"callback"}\n\n', handlers: { onChunk: () => { throw new Error('callback failure') } }, expected: { code: 'ai_provider_error' } },
  ]

  try {
    for (const current of cases) {
      let reads = 0
      let cancelled = 0
      let released = 0
      globalThis.fetch = async () => ({
        ok: true,
        headers: { get: () => 'text/event-stream' },
        body: { getReader: () => ({
          read: async () => reads++ === 0
            ? { done: false, value: encoder.encode(current.frame) }
            : { done: true },
          cancel: async () => { cancelled += 1 },
          releaseLock: () => { released += 1 },
        }) },
      })

      if (current.expected) {
        await assert.rejects(askAiAssistantStream({ question: '清理' }, current.handlers), (error) => {
          assert.deepEqual(error, current.expected)
          return true
        })
      } else {
        await askAiAssistantStream({ question: '清理' }, current.handlers)
      }
      assert.equal(cancelled, 1)
      assert.equal(released, 1)
    }

    let cancelled = 0
    let released = 0
    const controller = new AbortController()
    globalThis.fetch = async (_url, { signal }) => ({
      ok: true,
      headers: { get: () => 'text/event-stream' },
      body: { getReader: () => ({
        read: () => new Promise((resolve, reject) => {
          if (signal.aborted) {
            reject(new TypeError('interrupted'))
            return
          }
          signal.addEventListener('abort', () => reject(new TypeError('interrupted')))
        }),
        cancel: async () => { cancelled += 1 },
        releaseLock: () => { released += 1 },
      }) },
    })
    const pending = askAiAssistantStream({ question: '取消清理' }, {}, controller.signal)
    controller.abort()
    await assert.rejects(pending, (error) => error?.name === 'AbortError')
    assert.equal(cancelled, 1)
    assert.equal(released, 1)
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('JSON fallback receives and honors an abort signal before invoking callbacks', async () => {
  const originalFetch = globalThis.fetch
  const controller = new AbortController()
  let requestSignal
  let resolveRequest
  let requestStarted
  const started = new Promise((resolve) => { requestStarted = resolve })
  const events = []
  globalThis.fetch = async () => ({ ok: true, headers: { get: () => 'application/json' } })

  try {
    const pending = askAiAssistantStream(
      { question: '中止回退' },
      { onMetadata: () => events.push('metadata'), onChunk: () => events.push('chunk') },
      controller.signal,
      (_payload, options) => new Promise((resolve) => {
        requestSignal = options?.signal
        resolveRequest = resolve
        requestStarted()
      }),
    )
    await started
    controller.abort()
    resolveRequest({ answer: '不应显示', basis: '', sources: [] })

    await assert.rejects(pending, (error) => error?.name === 'AbortError')
    assert.equal(requestSignal, controller.signal)
    assert.equal(requestSignal.aborted, true)
    assert.deepEqual(events, [])
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('legacy JSON requests receive abort signals and ignore close and focus late answers', async () => {
  for (const action of ['close', 'focus']) {
    const activeFocus = ref({ kind: 'test_case', id: 42 })
    let resolveRequest
    let requestSignal
    let requestStarted
    const started = new Promise((resolve) => { requestStarted = resolve })
    const chat = useAiAssistantConversation({
      activeFocus,
      ask: (_payload, options) => new Promise((resolve) => {
        requestSignal = options?.signal
        resolveRequest = resolve
        requestStarted()
      }),
    })
    chat.openChat()
    chat.draft.value = `${action} 回退请求`
    const pending = chat.sendMessage()
    await started

    if (action === 'close') chat.closeChat()
    if (action === 'minimize') chat.minimizeChat()
    if (action === 'focus') activeFocus.value = { kind: 'test_case', id: 99 }
    resolveRequest({ answer: '迟到的 JSON 回答', basis: '', sources: [] })

    assert.equal(requestSignal.aborted, true, action)
    assert.equal(await pending, false, action)
    assert.deepEqual(chat.messages.value, [], action)
    assert.equal(chat.lastError.value, '', action)
  }
})

test('minimizing keeps legacy JSON messages, draft, and pending answer', async () => {
  let resolveRequest
  let requestSignal
  let requestStarted
  const started = new Promise((resolve) => { requestStarted = resolve })
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: (_payload, options) => new Promise((resolve) => {
      requestSignal = options?.signal
      resolveRequest = resolve
      requestStarted()
    }),
  })
  chat.openChat()
  chat.draft.value = '最小化后继续接收回答'
  const pending = chat.sendMessage()
  await started
  chat.draft.value = '最小化后保留的草稿'

  chat.minimizeChat()

  assert.equal(requestSignal.aborted, false)
  assert.equal(chat.isOpen.value, false)
  assert.equal(chat.draft.value, '最小化后保留的草稿')
  assert.deepEqual(chat.messages.value, [{ role: 'user', content: '最小化后继续接收回答' }])

  resolveRequest({ answer: '后台完成的回答', basis: '', sources: [] })
  assert.equal(await pending, true)
  chat.openChat()
  assert.equal(chat.isOpen.value, true)
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '最小化后继续接收回答' },
    { role: 'assistant', content: '后台完成的回答', basis: '', sources: [] },
  ])
})

test('stream HTTP 401 delegates only a normalized status and code to the centralized handler', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async () => ({
    ok: false,
    status: 401,
    headers: { get: () => 'application/json' },
    json: async () => ({ code: 'token_not_valid_single_session', detail: 'SECRET' }),
  })

  try {
    await assert.rejects(
      askAiAssistantStream(
        { question: '未授权' },
        {},
        undefined,
        undefined,
        (error) => calls.push(error),
      ),
      (error) => {
        assert.deepEqual(error, { code: '' })
        return true
      },
    )
  } finally {
    globalThis.fetch = originalFetch
  }

  assert.deepEqual(calls, [{
    config: {},
    response: { status: 401, data: { code: 'token_not_valid_single_session' } },
  }])
})

test('stream HTTP 401 drops unknown server codes before centralized handling', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async () => ({
    ok: false,
    status: 401,
    headers: { get: () => 'application/json' },
    json: async () => ({ code: 'provider-secret-code', detail: 'SECRET' }),
  })

  try {
    await assert.rejects(
      askAiAssistantStream({ question: '未授权未知码' }, {}, undefined, undefined, (error) => calls.push(error)),
      (error) => {
        assert.deepEqual(error, { code: '' })
        return true
      },
    )
  } finally {
    globalThis.fetch = originalFetch
  }

  assert.deepEqual(calls, [{ config: {}, response: { status: 401, data: { code: '' } } }])
})

test('phase SSE statuses drive all Chinese reply stages through the default conversation client', async () => {
  const originalFetch = globalThis.fetch
  const encoder = new TextEncoder()
  const bytes = encoder.encode('event: status\ndata: {"phase":"planning"}\n\nevent: status\ndata: {"phase":"querying"}\n\nevent: status\ndata: {"phase":"answering"}\n\nevent: chunk\ndata: {"text":"阶段完成"}\n\nevent: complete\ndata: {}\n\n')
  globalThis.fetch = async () => {
    let read = false
    return {
      ok: true,
      headers: { get: () => 'text/event-stream; charset=utf-8' },
      body: { getReader: () => ({ read: async () => {
        if (read) return { done: true }
        read = true
        return { done: false, value: bytes }
      } }) },
    }
  }

  try {
    const chat = useAiAssistantConversation({ activeFocus: ref(null) })
    const stages = []
    watch(chat.replyStage, (stage) => {
      if (stage) stages.push(stage)
    }, { flush: 'sync' })
    chat.draft.value = '阶段应该显示吗？'

    assert.equal(await chat.sendMessage(), true)
    assert.deepEqual(stages, ['正在识别问题…', '正在查询数据…', '正在生成回答…'])
    assert.equal(chat.replyStage.value, '')
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('a current AbortError clears a planning reply stage without surfacing an error', async () => {
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async (_payload, handlers) => {
      handlers.onStatus('planning')
      const error = new Error('aborted')
      error.name = 'AbortError'
      throw error
    },
  })
  chat.draft.value = '中止中的请求'

  assert.equal(await chat.sendMessage(), false)
  assert.equal(chat.isReplying.value, false)
  assert.equal(chat.replyStage.value, '')
  assert.equal(chat.lastError.value, '')
  assert.equal(chat.lastErrorCode.value, '')
})

test('streamed conversation appends chunks to one assistant message and resets its stage', async () => {
  const stages = []
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async (_payload, handlers) => {
      handlers.onStatus('planning')
      stages.push(chat.replyStage.value)
      handlers.onMetadata({ basis: '流式依据', sources: [{ kind: 'test_case', id: 42, label: '用例 #42' }] })
      handlers.onStatus('answering')
      stages.push(chat.replyStage.value)
      handlers.onChunk('第一段')
      handlers.onChunk('，第二段。')
      handlers.onMetadata({ basis: '补充流式依据', sources: [{ kind: 'execution', id: 42, label: '用例 #42 执行状态' }] })
    },
  })
  chat.draft.value = '流式回答会合并吗？'

  assert.equal(await chat.sendMessage(), true)
  assert.deepEqual(stages, ['正在识别问题…', '正在生成回答…'])
  assert.equal(chat.replyStage.value, '')
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '流式回答会合并吗？' },
    {
      role: 'assistant',
      content: '第一段，第二段。',
      basis: '补充流式依据',
      sources: [{ kind: 'execution', id: 42, label: '用例 #42 执行状态' }],
    },
  ])
})

test('streamed chunks update proxied assistant content before completion and notify deep observers', async () => {
  let handlers
  let complete
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async (_payload, nextHandlers) => {
      handlers = nextHandlers
      await new Promise((resolve) => { complete = resolve })
    },
  })
  const observedContents = []
  const stop = watch(chat.messages, (messages) => {
    observedContents.push(messages
      .filter((message) => message.role === 'assistant')
      .map((message) => message.content)
      .join(''))
  }, { deep: true, flush: 'sync' })
  chat.draft.value = '请分段回答'
  const pending = chat.sendMessage()

  handlers.onStatus('answering')
  handlers.onChunk('第一段')
  await nextTick()
  assert.equal(chat.messages.value.at(-1).content, '第一段')

  handlers.onChunk('，第二段')
  await nextTick()
  assert.equal(chat.messages.value.at(-1).content, '第一段，第二段')
  assert.deepEqual(observedContents.filter(Boolean), ['第一段', '第一段，第二段'])

  complete()
  assert.equal(await pending, true)
  stop()
})

test('waits for the first non-empty answer chunk before creating an assistant message', async () => {
  let handlers
  let complete
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async (_payload, nextHandlers) => new Promise((resolve) => {
      handlers = nextHandlers
      complete = resolve
    }),
  })

  chat.draft.value = '何时显示正文？'
  const pending = chat.sendMessage()
  await nextTick()

  handlers.onStatus('planning')
  handlers.onStatus('answering')
  await nextTick()
  assert.equal(chat.isWaitingForFirstAnswerChunk.value, true)
  assert.deepEqual(chat.messages.value, [{ role: 'user', content: '何时显示正文？' }])

  handlers.onChunk('   ')
  assert.equal(chat.isWaitingForFirstAnswerChunk.value, true)
  assert.equal(chat.messages.value.length, 1)

  handlers.onChunk('第一段回答。')
  await nextTick()
  assert.equal(chat.isWaitingForFirstAnswerChunk.value, false)
  assert.equal(chat.messages.value.at(-1).content, '   第一段回答。')

  complete()
  assert.equal(await pending, true)
})

test('rotates one safe progress detail until the first answer chunk arrives', async () => {
  let handlers
  let complete
  let intervalHandler
  let clearCalls = 0
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    setInterval: (nextHandler, delay) => {
      assert.equal(delay, 1200)
      intervalHandler = nextHandler
      return 'progress-timer'
    },
    clearInterval: (timer) => {
      assert.equal(timer, 'progress-timer')
      clearCalls += 1
    },
    askStream: async (_payload, nextHandlers) => new Promise((resolve) => {
      handlers = nextHandlers
      complete = resolve
    }),
  })

  chat.draft.value = '统计执行情况'
  const pending = chat.sendMessage()
  await nextTick()

  assert.equal(chat.replyProgressDetail.value, '正在分析问题关键点…')
  intervalHandler()
  assert.equal(chat.replyProgressDetail.value, '正在确认查询范围…')

  handlers.onStatus('querying')
  assert.equal(chat.replyProgressDetail.value, '正在读取相关数据…')

  handlers.onChunk('正文开始')
  assert.equal(chat.replyProgressDetail.value, '')
  assert.equal(clearCalls, 2)

  complete()
  assert.equal(await pending, true)
})

test('streamed safe failures and invalidated requests do not commit late chunks', async () => {
  let handlers
  let signal
  const activeFocus = ref({ kind: 'test_case', id: 42 })
  const chat = useAiAssistantConversation({
    activeFocus,
    askStream: async (_payload, nextHandlers, nextSignal) => {
      handlers = nextHandlers
      signal = nextSignal
      await new Promise((resolve) => setTimeout(resolve, 0))
      if (signal.aborted) {
        const error = new Error('aborted')
        error.name = 'AbortError'
        throw error
      }
      handlers.onStatus('answering')
      handlers.onChunk('不应出现')
    },
  })
  chat.draft.value = '关闭后忽略流式数据'
  const pending = chat.sendMessage()
  chat.closeChat()

  assert.equal(signal.aborted, true)
  assert.equal(await pending, false)
  assert.deepEqual(chat.messages.value, [])
  assert.equal(chat.lastError.value, '')

  const failureChat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async () => { throw { code: 'ai_provider_timeout', detail: 'never show this' } },
  })
  failureChat.draft.value = '错误码'
  assert.equal(await failureChat.sendMessage(), false)
  assert.equal(failureChat.lastErrorCode.value, 'ai_provider_timeout')
  assert.equal(failureChat.lastError.value, 'AI 服务响应超时，请稍后重试')
  assert.equal(failureChat.replyStage.value, '')
})

test('close and focus changes abort stream requests and ignore late events', async () => {
  for (const action of ['close', 'focus']) {
    const activeFocus = ref({ kind: 'test_case', id: 42 })
    let handlers
    let signal
    const chat = useAiAssistantConversation({
      activeFocus,
      askStream: (_payload, nextHandlers, nextSignal) => new Promise((resolve, reject) => {
        handlers = nextHandlers
        signal = nextSignal
        nextSignal.addEventListener('abort', () => {
          const error = new Error('aborted')
          error.name = 'AbortError'
          reject(error)
        })
      }),
    })
    chat.openChat()
    chat.draft.value = `${action} 后不应保留回复`
    const pending = chat.sendMessage()

    if (action === 'close') chat.closeChat()
    if (action === 'minimize') chat.minimizeChat()
    if (action === 'focus') activeFocus.value = { kind: 'test_case', id: 99 }
    handlers.onStatus('answering')
    handlers.onChunk('迟到的回答')

    assert.equal(signal.aborted, true, action)
    assert.equal(await pending, false, action)
    assert.deepEqual(chat.messages.value, [], action)
    assert.equal(chat.lastError.value, '', action)
    assert.equal(chat.replyStage.value, '', action)
  }
})

test('minimizing keeps a stream request active and restores its chat history', async () => {
  let handlers
  let signal
  let complete
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: (_payload, nextHandlers, nextSignal) => new Promise((resolve) => {
      handlers = nextHandlers
      signal = nextSignal
      complete = resolve
    }),
  })
  chat.openChat()
  chat.draft.value = '最小化后保留流式回答'
  const pending = chat.sendMessage()
  chat.draft.value = '继续编辑的草稿'

  chat.minimizeChat()
  chat.openChat()

  assert.equal(signal.aborted, false)
  assert.equal(chat.isOpen.value, true)
  assert.equal(chat.isReplying.value, true)

  handlers.onStatus('answering')
  handlers.onChunk('流式回答仍在继续。')
  complete()

  assert.equal(signal.aborted, false)
  assert.equal(await pending, true)
  assert.equal(chat.isOpen.value, true)
  assert.equal(chat.draft.value, '继续编辑的草稿')
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '最小化后保留流式回答' },
    { role: 'assistant', content: '流式回答仍在继续。', basis: '', sources: [] },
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

test('sends bounded completed history and a deterministic older summary', async () => {
  const payloads = []
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    askStream: async (payload, handlers) => {
      payloads.push(payload)
      handlers.onChunk('本轮回答')
    },
  })
  chat.messages.value = [
    { role: 'user', content: '最早的问题：项目 A 版本 V1' },
    { role: 'assistant', content: '最早的结论', basis: '不应发送', sources: [{ id: 1 }] },
    { role: 'user', content: '第二轮问题' },
    { role: 'assistant', content: '第二轮结论' },
    { role: 'user', content: '第三轮问题' },
    { role: 'assistant', content: '第三轮结论' },
    { role: 'user', content: '第四轮问题' },
    { role: 'assistant', content: '', basis: '未完成回答不应发送' },
  ]
  chat.draft.value = '请继续统计这个版本'

  assert.equal(await chat.sendMessage(), true)
  assert.equal(payloads[0].question, '请继续统计这个版本')
  assert.deepEqual(
    payloads[0].conversation_context.recent_messages.map((item) => item.content),
    ['最早的结论', '第二轮问题', '第二轮结论', '第三轮问题', '第三轮结论', '第四轮问题'],
  )
  assert.match(payloads[0].conversation_context.summary, /项目 A 版本 V1/)
  assert.doesNotMatch(JSON.stringify(payloads[0].conversation_context), /请继续统计这个版本|不应发送|sources|basis/)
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
    askStream: async (payload, handlers) => {
      payloads.push(payload)
      requestCount += 1
      if (requestCount === 1) {
        throw { response: { data: { code: 'ai_provider_timeout', detail: 'https://provider.example/token-secret' } } }
      }
      handlers.onMetadata({ basis: '系统聚合统计', sources: [] })
      handlers.onChunk('稍后重试成功。')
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

test('minimizing preserves completed in-memory chat history', async () => {
  const chat = useAiAssistantConversation({
    activeFocus: ref(null),
    ask: async () => ({ answer: '已完成的回答', basis: '', sources: [] }),
  })
  chat.openChat()
  chat.draft.value = '已完成的问题'
  await chat.sendMessage()
  chat.draft.value = '最小化后保留的草稿'

  chat.minimizeChat()

  assert.equal(chat.isOpen.value, false)
  assert.equal(chat.draft.value, '最小化后保留的草稿')
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '已完成的问题' },
    { role: 'assistant', content: '已完成的回答', basis: '', sources: [] },
  ])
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

  assert.match(source, /return post\(\s*['"]ai\/assistant\/query\/['"]\s*,\s*payload\s*,\s*config\s*\)/)
  assert.match(source, /const normalizeFocus = \(focus\) =>/)
  assert.match(source, /const normalizeConversationContext = \(context\) =>/)
  assert.match(source, /\['user', 'assistant'\]\.includes\(message\?\.role\)/)
  assert.match(source, /conversation_context: normalizedContext/)
  assert.doesNotMatch(source, /test_case_id|context_fields|page_text|pageText|document\.body|innerText/)
})

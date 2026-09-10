import { normalizeAiAssistantId } from '../composables/aiAssistantIdentifiers.js'

const normalizeFocus = (focus) => {
  const id = normalizeAiAssistantId(focus?.id)
  return focus?.kind === 'test_case' && id
    ? { kind: 'test_case', id }
    : null
}

const normalizeText = (value, maximumLength) => {
  if (typeof value !== 'string') return ''
  return value.trim().slice(0, maximumLength)
}

const normalizeConversationContext = (context) => {
  if (!context || typeof context !== 'object' || Array.isArray(context)) return null

  const summary = normalizeText(context.summary, 1200)
  const recentMessages = Array.isArray(context.recent_messages)
    ? context.recent_messages
      .map((message) => {
        const content = normalizeText(message?.content, 1000)
        return ['user', 'assistant'].includes(message?.role) && content
          ? { role: message.role, content }
          : null
      })
      .filter(Boolean)
      .slice(-6)
    : []

  return summary || recentMessages.length
    ? { summary, recent_messages: recentMessages }
    : null
}

const createPayload = ({ question, focus, conversation_context: conversationContext } = {}) => {
  const normalizedFocus = normalizeFocus(focus)
  const normalizedContext = normalizeConversationContext(conversationContext)
  const payload = normalizedFocus ? { question, focus: normalizedFocus } : { question }
  return normalizedContext ? { ...payload, conversation_context: normalizedContext } : payload
}

const safeErrorCodes = new Set([
  'ai_model_not_configured',
  'ai_provider_timeout',
  'ai_provider_error',
  'ai_query_needs_clarification',
])

const normalizeUnauthorizedCode = (code) => code === 'token_not_valid_single_session' ? code : ''

const toSafeError = (code) => ({ code: safeErrorCodes.has(code) ? code : '' })

const isAbortError = (error) => error?.name === 'AbortError'

const createAbortError = () => {
  const error = new Error('The request was aborted')
  error.name = 'AbortError'
  return error
}

const toSafeFailure = (error, signal) => {
  if (isAbortError(error)) return error
  if (signal?.aborted) return createAbortError()
  return toSafeError(error?.response?.data?.code || error?.code || 'ai_provider_error')
}

const readSafeErrorCode = async (response) => {
  const contentType = response.headers?.get?.('content-type') || ''
  if (!/application\/json/i.test(contentType) || typeof response.json !== 'function') {
    return ''
  }

  try {
    const payload = await response.json()
    return typeof payload?.code === 'string' ? payload.code : ''
  } catch {
    return ''
  }
}

const parseEvent = (record, handlers) => {
  const lines = record.replace(/\r/g, '').split('\n')
  let eventName = 'message'
  const dataLines = []

  for (const line of lines) {
    if (line.startsWith('event:')) eventName = line.slice(6).trim()
    if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
  }

  if (!['status', 'metadata', 'chunk', 'complete', 'error'].includes(eventName)) return false

  let payload
  try {
    payload = JSON.parse(dataLines.join('\n'))
  } catch {
    return false
  }

  const phase = payload?.phase || payload?.stage
  if (eventName === 'status' && ['planning', 'querying', 'answering'].includes(phase)) {
    handlers.onStatus?.(phase)
  } else if (eventName === 'metadata' && payload && typeof payload === 'object' && !Array.isArray(payload)) {
    handlers.onMetadata?.(payload)
  } else if (eventName === 'chunk' && typeof payload?.text === 'string') {
    handlers.onChunk?.(payload.text)
  } else if (eventName === 'error') {
    throw toSafeError(payload?.code)
  }

  return eventName === 'complete'
}

export const createAiAssistantClient = (post) => (params = {}, options = {}) => {
  const payload = createPayload(params)
  const config = options.signal ? { timeout: 125000, signal: options.signal } : { timeout: 125000 }

  return post('ai/assistant/query/', payload, config)
}

export const askAiAssistant = async (params, options) => {
  const { default: api } = await import('./index.js')
  return createAiAssistantClient(api.post.bind(api))(params, options)
}

const fallbackToJson = async (params, handlers, signal, askJson) => {
  try {
    if (signal?.aborted) throw createAbortError()
    const response = await askJson(params, { signal })
    if (signal?.aborted) throw createAbortError()
    handlers.onMetadata?.({ basis: response?.basis, sources: response?.sources })
    if (signal?.aborted) throw createAbortError()
    handlers.onChunk?.(typeof response?.answer === 'string' ? response.answer : '')
    return response
  } catch (error) {
    throw toSafeFailure(error, signal)
  }
}

const handleUnauthorizedFetchResponse = async (error) => {
  const { handleUnauthorizedResponse } = await import('./index.js')
  return handleUnauthorizedResponse(error)
}

export const askAiAssistantStream = async (
  params,
  handlers = {},
  signal,
  askJson = askAiAssistant,
  handleUnauthorized = handleUnauthorizedFetchResponse,
) => {
  const fetchRequest = globalThis.fetch
  if (typeof fetchRequest !== 'function' || typeof globalThis.ReadableStream === 'undefined') {
    return fallbackToJson(params, handlers, signal, askJson)
  }

  let token = ''
  try {
    token = globalThis.localStorage?.getItem?.('token') || ''
  } catch {
    token = ''
  }
  const headers = { 'Content-Type': 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetchRequest('/api/ai/assistant/stream/', {
      method: 'POST',
      headers,
      body: JSON.stringify(createPayload(params)),
      signal,
    })
  } catch (error) {
    throw toSafeFailure(error, signal)
  }

  if (!response?.ok) {
    const code = await readSafeErrorCode(response || {})
    if (response?.status === 401) {
      await handleUnauthorized({
        config: {},
        response: { status: 401, data: { code: normalizeUnauthorizedCode(code) } },
      })
    }
    throw toSafeError(code)
  }

  const contentType = response.headers?.get?.('content-type') || ''
  if (!/text\/event-stream/i.test(contentType) || typeof response.body?.getReader !== 'function') {
    return fallbackToJson(params, handlers, signal, askJson)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let completed = false

  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })

      let separatorIndex = buffer.search(/\r?\n\r?\n/)
      while (separatorIndex >= 0) {
        const record = buffer.slice(0, separatorIndex)
        const separator = buffer.match(/\r?\n\r?\n/)[0]
        buffer = buffer.slice(separatorIndex + separator.length)
        if (parseEvent(record, handlers)) {
          completed = true
          return undefined
        }
        separatorIndex = buffer.search(/\r?\n\r?\n/)
      }

      if (done) break
    }

    if (!completed) throw toSafeError('ai_provider_error')
  } catch (error) {
    if (isAbortError(error) || signal?.aborted) throw toSafeFailure(error, signal)
    if (error && Object.prototype.hasOwnProperty.call(error, 'code')) throw toSafeError(error.code)
    throw toSafeError('ai_provider_error')
  } finally {
    try {
      await reader.cancel?.()
    } catch {
      // The request is already terminating; release the reader lock regardless.
    }
    reader.releaseLock?.()
  }
}

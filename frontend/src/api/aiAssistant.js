import { normalizeAiAssistantId } from '../composables/aiAssistantIdentifiers.js'

const normalizeFocus = (focus) => {
  const id = normalizeAiAssistantId(focus?.id)
  return focus?.kind === 'test_case' && id
    ? { kind: 'test_case', id }
    : null
}

const createPayload = ({ question, focus } = {}) => {
  const normalizedFocus = normalizeFocus(focus)
  return normalizedFocus ? { question, focus: normalizedFocus } : { question }
}

const safeErrorCodes = new Set([
  'ai_model_not_configured',
  'ai_provider_timeout',
  'ai_provider_error',
  'ai_query_needs_clarification',
])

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

export const createAiAssistantClient = (post) => ({ question, focus } = {}) => {
  const payload = createPayload({ question, focus })

  return post('ai/assistant/query/', payload, { timeout: 125000 })
}

export const askAiAssistant = async (params) => {
  const { default: api } = await import('./index.js')
  return createAiAssistantClient(api.post.bind(api))(params)
}

const fallbackToJson = async (params, handlers, signal, askJson) => {
  try {
    const response = await askJson(params)
    handlers.onMetadata?.({ basis: response?.basis, sources: response?.sources })
    handlers.onChunk?.(typeof response?.answer === 'string' ? response.answer : '')
    return response
  } catch (error) {
    throw toSafeFailure(error, signal)
  }
}

export const askAiAssistantStream = async (params, handlers = {}, signal, askJson = askAiAssistant) => {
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
    throw toSafeError(await readSafeErrorCode(response || {}))
  }

  const contentType = response.headers?.get?.('content-type') || ''
  if (!/text\/event-stream/i.test(contentType) || typeof response.body?.getReader !== 'function') {
    return fallbackToJson(params, handlers, signal, askJson)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })

      let separatorIndex = buffer.search(/\r?\n\r?\n/)
      while (separatorIndex >= 0) {
        const record = buffer.slice(0, separatorIndex)
        const separator = buffer.match(/\r?\n\r?\n/)[0]
        buffer = buffer.slice(separatorIndex + separator.length)
        if (parseEvent(record, handlers)) return undefined
        separatorIndex = buffer.search(/\r?\n\r?\n/)
      }

      if (done) break
    }
  } catch (error) {
    if (isAbortError(error) || signal?.aborted) throw toSafeFailure(error, signal)
    if (error && Object.prototype.hasOwnProperty.call(error, 'code')) throw toSafeError(error.code)
    throw toSafeError('ai_provider_error')
  }

  return undefined
}

import { computed, ref, watch } from 'vue'

import { normalizeAiAssistantId } from './aiAssistantIdentifiers.js'
import { useAiAssistantFocus } from './useAiAssistantFocus.js'

const safeErrorMessages = {
  ai_model_not_configured: 'AI 服务尚未配置',
  ai_provider_timeout: 'AI 服务响应超时，请稍后重试',
  ai_provider_error: 'AI 服务暂时不可用，请稍后重试',
  ai_query_needs_clarification: '请补充查询范围或条件后再试',
}

const normalizeFocus = (focus) => {
  const id = focus?.kind === 'test_case' ? normalizeAiAssistantId(focus.id) : null
  return id ? { kind: 'test_case', id } : null
}

const sameFocus = (left, right) => left?.kind === right?.kind && left?.id === right?.id

const normalizeSources = (sources) => Array.isArray(sources)
  ? sources
    .map((source) => {
      const id = normalizeAiAssistantId(source?.id)
      const label = typeof source?.label === 'string' ? source.label.trim() : ''
      return id && label && typeof source?.kind === 'string'
        ? { kind: source.kind, id, label }
        : null
    })
    .filter(Boolean)
  : []

const getErrorCode = (error) => error?.response?.data?.code || error?.code || ''

const getSafeErrorMessage = (errorCode) => safeErrorMessages[errorCode]
  || '暂时无法完成本次问答，请稍后重试'

const defaultAskStream = async (payload, handlers, signal) => {
  const { askAiAssistantStream } = await import('../api/aiAssistant.js')
  return askAiAssistantStream(payload, handlers, signal)
}

const stageMessages = {
  planning: '正在识别问题…',
  querying: '正在查询数据…',
  answering: '正在生成回答…',
}

const progressDetailMessages = {
  planning: ['正在分析问题关键点…', '正在确认查询范围…', '正在准备查询条件…'],
  querying: ['正在读取相关数据…', '正在汇总查询结果…', '正在核对统计口径…'],
  answering: ['正在整理回答结构…', '正在生成可读说明…', '正在补充数据依据…'],
}

const isAbortError = (error) => error?.name === 'AbortError'

const RECENT_MESSAGE_LIMIT = 6
const MESSAGE_CONTENT_LIMIT = 1000
const SUMMARY_CONTENT_LIMIT = 1200

const trimToLimit = (text, maximumLength) => {
  if (text.length <= maximumLength) return text
  const prefixLength = Math.ceil((maximumLength - 1) / 2)
  const suffixLength = Math.floor((maximumLength - 1) / 2)
  return `${text.slice(0, prefixLength)}…${text.slice(-suffixLength)}`
}

const normalizeConversationMessage = (message) => {
  const content = typeof message?.content === 'string'
    ? message.content.trim()
    : ''
  return ['user', 'assistant'].includes(message?.role) && content
    ? { role: message.role, content: trimToLimit(content, MESSAGE_CONTENT_LIMIT) }
    : null
}

const summarizeOlderMessages = (messages) => trimToLimit(
  messages
    .map((message) => `${message.role === 'user' ? '用户' : '助手'}：${message.content}`)
    .join('\n'),
  SUMMARY_CONTENT_LIMIT,
)

export const buildConversationContext = (messages) => {
  const completedMessages = Array.isArray(messages)
    ? messages.map(normalizeConversationMessage).filter(Boolean)
    : []
  const recentMessages = completedMessages.slice(-RECENT_MESSAGE_LIMIT)
  const olderMessages = completedMessages.slice(0, -RECENT_MESSAGE_LIMIT)
  const summary = summarizeOlderMessages(olderMessages)

  return summary || recentMessages.length
    ? { summary, recent_messages: recentMessages }
    : null
}

export const useAiAssistantConversation = ({
  ask,
  askStream,
  activeFocus,
  setInterval: setIntervalImpl = setInterval,
  clearInterval: clearIntervalImpl = clearInterval,
} = {}) => {
  const sharedFocus = useAiAssistantFocus()
  const focusRef = activeFocus || sharedFocus.activeFocus
  const streamAsk = askStream || (ask
    ? async (payload, handlers, signal) => {
      const response = await ask(payload, { signal })
      if (signal?.aborted) {
        const error = new Error('The request was aborted')
        error.name = 'AbortError'
        throw error
      }
      handlers.onMetadata?.({ basis: response?.basis, sources: response?.sources })
      if (signal?.aborted) {
        const error = new Error('The request was aborted')
        error.name = 'AbortError'
        throw error
      }
      handlers.onChunk?.(typeof response?.answer === 'string' ? response.answer : '')
      return response
    }
    : defaultAskStream)
  const isOpen = ref(false)
  const draft = ref('')
  const messages = ref([])
  const isReplying = ref(false)
  const isWaitingForFirstAnswerChunk = ref(false)
  const lastError = ref('')
  const lastErrorCode = ref('')
  const lastRequest = ref(null)
  const replyStage = ref('')
  const replyProgressDetail = ref('')
  let requestVersion = 0
  let activeRequest = null
  let replyProgressTimer = null
  let replyProgressStage = ''

  const isCurrentRequest = (request) => request.version === requestVersion
    && sameFocus(request.focus, normalizeFocus(focusRef.value))
  const canRetry = computed(() => Boolean(
    lastRequest.value
    && lastError.value
    && !isReplying.value
    && isCurrentRequest(lastRequest.value),
  ))

  const clearReplyProgress = () => {
    if (replyProgressTimer !== null) {
      clearIntervalImpl(replyProgressTimer)
      replyProgressTimer = null
    }
    replyProgressStage = ''
    replyProgressDetail.value = ''
  }

  const startReplyProgress = (stage) => {
    const details = progressDetailMessages[stage]
    if (!details || (replyProgressStage === stage && replyProgressTimer !== null)) return

    clearReplyProgress()
    replyProgressStage = stage
    let detailIndex = 0
    replyProgressDetail.value = details[detailIndex]
    replyProgressTimer = setIntervalImpl(() => {
      detailIndex = (detailIndex + 1) % details.length
      replyProgressDetail.value = details[detailIndex]
    }, 1200)
  }

  const invalidateConversation = () => {
    if (activeRequest?.version === requestVersion) {
      activeRequest.controller.abort()
    }
    requestVersion += 1
    activeRequest = null
    draft.value = ''
    messages.value = []
    isReplying.value = false
    isWaitingForFirstAnswerChunk.value = false
    clearReplyProgress()
    lastError.value = ''
    lastErrorCode.value = ''
    lastRequest.value = null
    replyStage.value = ''
  }

  watch(focusRef, (nextFocus, previousFocus) => {
    if (!sameFocus(normalizeFocus(nextFocus), normalizeFocus(previousFocus))) {
      invalidateConversation()
    }
  }, { flush: 'sync' })

  const openChat = () => {
    isOpen.value = true
  }

  const closeChat = () => {
    isOpen.value = false
    invalidateConversation()
  }

  const minimizeChat = () => {
    isOpen.value = false
  }

  const submitRequest = async (request, addUserMessage) => {
    if (isReplying.value || !isCurrentRequest(request)) {
      return false
    }

    isReplying.value = true
    isWaitingForFirstAnswerChunk.value = true
    startReplyProgress('planning')
    lastError.value = ''
    lastErrorCode.value = ''

    if (addUserMessage) {
      messages.value.push({ role: 'user', content: request.payload.question })
    }

    const controller = new AbortController()
    activeRequest = { ...request, controller }
    let assistantIndex = -1
    let metadata = { basis: '', sources: [] }
    let pendingAnswerPrefix = ''
    const getAssistantMessage = () => assistantIndex >= 0 ? messages.value[assistantIndex] : null
    const ensureAssistantMessage = () => {
      let assistantMessage = getAssistantMessage()
      if (!assistantMessage && isCurrentRequest(request)) {
        messages.value.push({
          role: 'assistant',
          content: '',
          basis: metadata.basis,
          sources: metadata.sources,
        })
        assistantIndex = messages.value.length - 1
        assistantMessage = getAssistantMessage()
      }
      return assistantMessage
    }

    try {
      await streamAsk(request.payload, {
        onStatus: (stage) => {
          if (!isCurrentRequest(request)) return
          replyStage.value = stageMessages[stage] || ''
          startReplyProgress(stage)
        },
        onMetadata: (nextMetadata) => {
          if (!isCurrentRequest(request)) return
          metadata = {
            basis: typeof nextMetadata?.basis === 'string' ? nextMetadata.basis.trim() : '',
            sources: normalizeSources(nextMetadata?.sources),
          }
          const assistantMessage = getAssistantMessage()
          if (assistantMessage) {
            assistantMessage.basis = metadata.basis
            assistantMessage.sources = metadata.sources
          }
        },
        onChunk: (text) => {
          if (!isCurrentRequest(request) || typeof text !== 'string' || !text) return

          if (!isWaitingForFirstAnswerChunk.value) {
            const assistantMessage = ensureAssistantMessage()
            if (assistantMessage) assistantMessage.content += text
            return
          }

          pendingAnswerPrefix += text
          if (!/\S/.test(pendingAnswerPrefix)) return

          const assistantMessage = ensureAssistantMessage()
          if (!assistantMessage) return
          assistantMessage.content += pendingAnswerPrefix
          pendingAnswerPrefix = ''
          isWaitingForFirstAnswerChunk.value = false
          clearReplyProgress()
        },
      }, controller.signal)

      const answer = getAssistantMessage()?.content.trim() || ''
      if (!answer) {
        throw new Error('AI returned an empty answer')
      }

      if (!isCurrentRequest(request)) {
        return false
      }

      lastRequest.value = null
      replyStage.value = ''
      return true
    } catch (error) {
      if (!isCurrentRequest(request)) {
        return false
      }

      if (isAbortError(error) || controller.signal.aborted) {
        return false
      }

      const assistantMessage = getAssistantMessage()
      if (assistantMessage && !assistantMessage.content.trim()) {
        messages.value = messages.value.filter((message) => message !== assistantMessage)
      }

      const errorCode = getErrorCode(error)
      lastErrorCode.value = errorCode
      lastError.value = getSafeErrorMessage(errorCode)
      replyStage.value = ''
      return false
    } finally {
      if (isCurrentRequest(request)) {
        isReplying.value = false
        isWaitingForFirstAnswerChunk.value = false
        clearReplyProgress()
        replyStage.value = ''
        if (activeRequest?.version === request.version) activeRequest = null
      }
    }
  }

  const sendMessage = async () => {
    const question = draft.value.trim()
    if (!question || isReplying.value) {
      return false
    }

    requestVersion += 1
    const focus = normalizeFocus(focusRef.value)
    const conversationContext = buildConversationContext(messages.value)
    const payload = {
      question,
      ...(focus ? { focus } : {}),
      ...(conversationContext ? { conversation_context: conversationContext } : {}),
    }
    const request = { payload, focus, version: requestVersion }

    draft.value = ''
    lastRequest.value = request
    return submitRequest(request, true)
  }

  const retryLastMessage = () => {
    const request = lastRequest.value
    if (!canRetry.value || !request) {
      return Promise.resolve(false)
    }

    return submitRequest(request, false)
  }

  return {
    isOpen,
    draft,
    messages,
    isReplying,
    isWaitingForFirstAnswerChunk,
    lastError,
    lastErrorCode,
    replyStage,
    replyProgressDetail,
    canRetry,
    openChat,
    closeChat,
    minimizeChat,
    sendMessage,
    retryLastMessage,
  }
}

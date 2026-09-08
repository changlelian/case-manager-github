import { computed, ref, watch } from 'vue'

import { useAiAssistantFocus } from './useAiAssistantFocus.js'

const safeErrorMessages = {
  ai_model_not_configured: 'AI 服务尚未配置',
  ai_provider_timeout: 'AI 服务响应超时，请稍后重试',
  ai_provider_error: 'AI 服务暂时不可用，请稍后重试',
  ai_query_needs_clarification: '请补充查询范围或条件后再试',
}

const normalizePositiveId = (value) => {
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

const normalizeFocus = (focus) => {
  const id = focus?.kind === 'test_case' ? normalizePositiveId(focus.id) : null
  return id ? { kind: 'test_case', id } : null
}

const sameFocus = (left, right) => left?.kind === right?.kind && left?.id === right?.id

const normalizeSources = (sources) => Array.isArray(sources)
  ? sources
    .map((source) => {
      const id = normalizePositiveId(source?.id)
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

const defaultAsk = async (payload) => {
  const { askAiAssistant } = await import('../api/aiAssistant.js')
  return askAiAssistant(payload)
}

export const useAiAssistantConversation = ({ ask = defaultAsk, activeFocus } = {}) => {
  const sharedFocus = useAiAssistantFocus()
  const focusRef = activeFocus || sharedFocus.activeFocus
  const isOpen = ref(false)
  const draft = ref('')
  const messages = ref([])
  const isReplying = ref(false)
  const lastError = ref('')
  const lastErrorCode = ref('')
  const lastRequest = ref(null)
  let requestVersion = 0

  const isCurrentRequest = (request) => request.version === requestVersion
    && sameFocus(request.focus, normalizeFocus(focusRef.value))
  const canRetry = computed(() => Boolean(
    lastRequest.value
    && lastError.value
    && !isReplying.value
    && isCurrentRequest(lastRequest.value),
  ))

  const invalidateConversation = () => {
    requestVersion += 1
    draft.value = ''
    messages.value = []
    isReplying.value = false
    lastError.value = ''
    lastErrorCode.value = ''
    lastRequest.value = null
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
    closeChat()
  }

  const submitRequest = async (request, addUserMessage) => {
    if (isReplying.value || !isCurrentRequest(request)) {
      return false
    }

    isReplying.value = true
    lastError.value = ''
    lastErrorCode.value = ''

    if (addUserMessage) {
      messages.value.push({ role: 'user', content: request.payload.question })
    }

    try {
      const response = await ask(request.payload)
      const answer = typeof response?.answer === 'string' ? response.answer.trim() : ''
      if (!answer) {
        throw new Error('AI returned an empty answer')
      }

      if (!isCurrentRequest(request)) {
        return false
      }

      messages.value.push({
        role: 'assistant',
        content: answer,
        basis: typeof response?.basis === 'string' ? response.basis.trim() : '',
        sources: normalizeSources(response?.sources),
      })
      lastRequest.value = null
      return true
    } catch (error) {
      if (!isCurrentRequest(request)) {
        return false
      }

      const errorCode = getErrorCode(error)
      lastErrorCode.value = errorCode
      lastError.value = getSafeErrorMessage(errorCode)
      return false
    } finally {
      if (isCurrentRequest(request)) {
        isReplying.value = false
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
    const payload = focus ? { question, focus } : { question }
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
    lastError,
    lastErrorCode,
    canRetry,
    openChat,
    closeChat,
    minimizeChat,
    sendMessage,
    retryLastMessage,
  }
}

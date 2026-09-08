import { computed, ref, watch } from 'vue'

const safeErrorMessages = {
  ai_model_not_configured: 'AI 服务尚未配置',
  ai_provider_timeout: 'AI 服务响应超时，请稍后重试',
  ai_provider_error: 'AI 服务暂时不可用，请稍后重试',
}

const getErrorCode = (error) => error?.response?.data?.code || error?.code || ''

const getSafeErrorMessage = (errorCode) => safeErrorMessages[errorCode]
  || '暂时无法完成本次问答，请稍后重试'

const normalizeTestCaseId = (testCaseId) => {
  const normalizedId = Number(testCaseId)
  return Number.isInteger(normalizedId) && normalizedId > 0 ? normalizedId : null
}

export const useAiChatConversation = ({ ask, activeTestCaseId }) => {
  const isOpen = ref(false)
  const draft = ref('')
  const messages = ref([])
  const isReplying = ref(false)
  const lastError = ref('')
  const lastErrorCode = ref('')
  const lastRequest = ref(null)
  let contextVersion = 0

  const getActiveTestCaseId = () => normalizeTestCaseId(activeTestCaseId?.value)
  const matchesActiveContext = (testCaseId) => !activeTestCaseId
    || getActiveTestCaseId() === normalizeTestCaseId(testCaseId)
  const isCurrentRequest = (request) => request.contextVersion === contextVersion
    && matchesActiveContext(request.testCaseId)
  const canRetry = computed(() => Boolean(
    lastRequest.value
    && lastError.value
    && isCurrentRequest(lastRequest.value)
    && !isReplying.value,
  ))

  const invalidateContext = () => {
    contextVersion += 1
    draft.value = ''
    messages.value = []
    isReplying.value = false
    lastRequest.value = null
    lastError.value = ''
    lastErrorCode.value = ''
  }

  if (activeTestCaseId) {
    watch(activeTestCaseId, (nextTestCaseId, previousTestCaseId) => {
      if (normalizeTestCaseId(nextTestCaseId) !== normalizeTestCaseId(previousTestCaseId)) {
        invalidateContext()
      }
    }, { flush: 'sync' })
  }

  const openChat = () => {
    isOpen.value = true
  }

  const closeChat = () => {
    isOpen.value = false
  }

  const submitRequest = async (request, addUserMessage) => {
    if (isReplying.value) {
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
        contextFields: Array.isArray(response.context_fields) ? response.context_fields : [],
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

  const sendMessage = async ({ testCaseId, contextFields }) => {
    const question = draft.value.trim()

    const normalizedTestCaseId = normalizeTestCaseId(testCaseId)

    if (!question || !normalizedTestCaseId || !matchesActiveContext(normalizedTestCaseId) || isReplying.value) {
      return false
    }

    const request = {
      payload: {
        test_case_id: normalizedTestCaseId,
        question,
        context_fields: Array.isArray(contextFields) ? [...contextFields] : [],
      },
      testCaseId: normalizedTestCaseId,
      contextVersion,
    }

    draft.value = ''
    lastRequest.value = request
    return submitRequest(request, true)
  }

  const retryLastMessage = ({ testCaseId } = {}) => {
    const normalizedTestCaseId = normalizeTestCaseId(testCaseId)
    const request = lastRequest.value

    if (
      !canRetry.value
      || !request
      || !normalizedTestCaseId
      || normalizedTestCaseId !== request.testCaseId
      || !matchesActiveContext(normalizedTestCaseId)
    ) {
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
    sendMessage,
    retryLastMessage,
  }
}

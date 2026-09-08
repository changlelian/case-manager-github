import { computed, ref } from 'vue'

const safeErrorMessages = {
  ai_model_not_configured: 'AI 服务尚未配置',
  ai_provider_timeout: 'AI 服务响应超时，请稍后重试',
  ai_provider_error: 'AI 服务暂时不可用，请稍后重试',
}

const getErrorCode = (error) => error?.response?.data?.code || error?.code || ''

const getSafeErrorMessage = (errorCode) => safeErrorMessages[errorCode]
  || '暂时无法完成本次问答，请稍后重试'

const hasExistingTestCase = (testCaseId) => Number.isInteger(Number(testCaseId)) && Number(testCaseId) > 0

export const useAiChatConversation = ({ ask }) => {
  const isOpen = ref(false)
  const draft = ref('')
  const messages = ref([])
  const isReplying = ref(false)
  const lastError = ref('')
  const lastErrorCode = ref('')
  const lastRequest = ref(null)
  const canRetry = computed(() => Boolean(lastRequest.value && lastError.value) && !isReplying.value)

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
      messages.value.push({ role: 'user', content: request.question })
    }

    try {
      const response = await ask(request)
      const answer = typeof response?.answer === 'string' ? response.answer.trim() : ''

      if (!answer) {
        throw new Error('AI returned an empty answer')
      }

      messages.value.push({
        role: 'assistant',
        content: answer,
        contextFields: Array.isArray(response.context_fields) ? response.context_fields : [],
      })
      lastRequest.value = null
      return true
    } catch (error) {
      const errorCode = getErrorCode(error)
      lastErrorCode.value = errorCode
      lastError.value = getSafeErrorMessage(errorCode)
      return false
    } finally {
      isReplying.value = false
    }
  }

  const sendMessage = async ({ testCaseId, contextFields }) => {
    const question = draft.value.trim()

    if (!question || !hasExistingTestCase(testCaseId) || isReplying.value) {
      return false
    }

    const request = {
      test_case_id: Number(testCaseId),
      question,
      context_fields: Array.isArray(contextFields) ? [...contextFields] : [],
    }

    draft.value = ''
    lastRequest.value = request
    return submitRequest(request, true)
  }

  const retryLastMessage = () => {
    if (!canRetry.value) {
      return Promise.resolve(false)
    }

    return submitRequest(lastRequest.value, false)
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

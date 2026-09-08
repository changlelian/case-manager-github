import { ref } from 'vue'

export const DEMO_AI_REPLY = '这是本地演示回复，后续可在这里接入真实 AI 服务。'
export const DEMO_AI_REPLY_DELAY = 450

export const useAiChatDemo = (
  { delay = DEMO_AI_REPLY_DELAY, schedule = (callback, timeout) => setTimeout(callback, timeout) } = {},
) => {
  const isOpen = ref(false)
  const draft = ref('')
  const messages = ref([])
  const isReplying = ref(false)

  const openChat = () => {
    isOpen.value = true
  }

  const closeChat = () => {
    isOpen.value = false
  }

  const sendMessage = () => {
    const content = draft.value.trim()

    if (!content || isReplying.value) {
      return false
    }

    messages.value.push({ role: 'user', content })
    draft.value = ''
    isReplying.value = true

    schedule(() => {
      messages.value.push({ role: 'assistant', content: DEMO_AI_REPLY })
      isReplying.value = false
    }, delay)

    return true
  }

  return {
    isOpen,
    draft,
    messages,
    isReplying,
    openChat,
    closeChat,
    sendMessage,
  }
}

import { ref } from 'vue'
import { normalizeAiAssistantId } from './aiAssistantIdentifiers.js'

const activeFocus = ref(null)

export const useAiAssistantFocus = () => {
  const setTestCaseFocus = (testCaseId) => {
    const id = normalizeAiAssistantId(testCaseId)
    activeFocus.value = id ? { kind: 'test_case', id } : null
  }

  const clearFocus = () => {
    activeFocus.value = null
  }

  return {
    activeFocus,
    setTestCaseFocus,
    clearFocus,
  }
}

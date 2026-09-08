import { ref } from 'vue'

const normalizePositiveId = (value) => {
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

const activeFocus = ref(null)

export const useAiAssistantFocus = () => {
  const setTestCaseFocus = (testCaseId) => {
    const id = normalizePositiveId(testCaseId)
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

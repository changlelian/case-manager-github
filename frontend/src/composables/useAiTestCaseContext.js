import { ref } from 'vue'

const activeTestCaseId = ref(null)

export const useAiTestCaseContext = () => {
  const setActiveTestCase = (testCaseId) => {
    activeTestCaseId.value = testCaseId || null
  }

  const clearActiveTestCase = () => {
    activeTestCaseId.value = null
  }

  return {
    activeTestCaseId,
    setActiveTestCase,
    clearActiveTestCase,
  }
}

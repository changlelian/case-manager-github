import api from './index.js'

const normalizeFocus = (focus) => {
  const id = Number(focus?.id)
  return focus?.kind === 'test_case' && Number.isInteger(id) && id > 0
    ? { kind: 'test_case', id }
    : null
}

export const askAiAssistant = ({ question, focus } = {}) => {
  const normalizedFocus = normalizeFocus(focus)
  const payload = normalizedFocus ? { question, focus: normalizedFocus } : { question }

  return api.post('ai/assistant/query/', payload, { timeout: 125000 })
}

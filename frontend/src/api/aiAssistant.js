import { normalizeAiAssistantId } from '../composables/aiAssistantIdentifiers.js'

const normalizeFocus = (focus) => {
  const id = normalizeAiAssistantId(focus?.id)
  return focus?.kind === 'test_case' && id
    ? { kind: 'test_case', id }
    : null
}

export const createAiAssistantClient = (post) => ({ question, focus } = {}) => {
  const normalizedFocus = normalizeFocus(focus)
  const payload = normalizedFocus ? { question, focus: normalizedFocus } : { question }

  return post('ai/assistant/query/', payload, { timeout: 125000 })
}

export const askAiAssistant = async (params) => {
  const { default: api } = await import('./index.js')
  return createAiAssistantClient(api.post.bind(api))(params)
}

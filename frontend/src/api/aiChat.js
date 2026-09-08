import api from './index'

export const askAiChat = ({ test_case_id, question, context_fields }) => api.post('ai/chat/', {
  test_case_id,
  question,
  context_fields,
}, {
  timeout: 125000,
})

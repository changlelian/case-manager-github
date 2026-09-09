import api from './index'

export const getAiSkills = (params = {}) => api.get('ai/skills/', { params })

export const getAiSkill = slug => api.get(`ai/skills/${slug}/`)

export const createAiSkill = data => api.post('ai/skills/', data)

export const updateAiSkill = (slug, data) => api.patch(`ai/skills/${slug}/`, data)

export const deleteAiSkill = slug => api.delete(`ai/skills/${slug}/`)

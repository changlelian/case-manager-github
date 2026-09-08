import api from './index'

export const getAiModels = (params = {}) => api.get('ai/models/', { params })

export const getAiModel = id => api.get(`ai/models/${id}/`)

export const createAiModel = data => api.post('ai/models/', data)

export const updateAiModel = (id, data) => api.patch(`ai/models/${id}/`, data)

export const deleteAiModel = id => api.delete(`ai/models/${id}/`)

export const setCurrentAiModel = id => api.post(`ai/models/${id}/set-current/`)

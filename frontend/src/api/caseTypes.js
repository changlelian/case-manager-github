import api from './index'

export const getCaseTypes = (project) => api.get('case-types/', { params: { project } })
export const createCaseType = (data) => api.post('case-types/', data)
export const updateCaseType = (id, data) => api.patch(`case-types/${id}/`, data)
export const setDefaultCaseType = (id) => api.post(`case-types/${id}/set-default/`)
export const deleteCaseType = (id) => api.delete(`case-types/${id}/`)

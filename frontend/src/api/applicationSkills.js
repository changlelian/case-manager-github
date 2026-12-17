import api from './index'

const path = 'automation/application-skills/'
export const getPreparationPolicy = () => api.get(path + 'preparation-policy/')
export const savePreparationPolicy = data => api.post(path + 'preparation-policy/', data)

export const getApplicationSkills = project => api.get(path, { params: { project } })
export const getPlatformSkills = () => api.get(path, { params: { kind: 'platform' } })
export const precheckApplicationSkill = params => api.get(`${path}precheck/`, { params })
export const createApplicationSkill = data => api.post(path, data)
export const updateApplicationSkill = (id, data) => api.patch(`${path}${id}/`, data)
export const publishApplicationSkill = id => api.post(`${path}${id}/publish/`)
export const deleteApplicationSkill = id => api.delete(`${path}${id}/`)

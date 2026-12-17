import api from './index'

const path = 'automation/execution-nodes/'

export const getExecutionNodes = () => api.get(path)
export const batchDeleteNodes = rows => api.post(path + 'batch-delete/', { ids: rows.map(row => row.id) })
export const createExecutionNode = data => api.post(path, data)
export const updateExecutionNode = (id, data) => api.patch(`${path}${id}/`, data)
export const createExecutionNodeTicket = id => api.post(`${path}${id}/start-ticket/`)
export const rotateExecutionNodeCredential = id => api.post(`${path}${id}/rotate-credential/`)

export const getNodeRunnerVersions = id => api.get(path + id + '/runner-versions/')
export const prepareNodeRunner = (id, host) => api.post(path + id + '/prepare-download/', { host }, { timeout: 40000 })

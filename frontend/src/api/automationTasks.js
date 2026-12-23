import api from './index'

const path = 'automation/tasks/'

export const getAutomationTasks = params => api.get(path, { params })
export const getAutomationTask = (id, after_id) => api.get(`${path}${id}/`, { params: { after_id } })
export const getExecutionCase = (id, caseId, signal) => api.get(`${path}${id}/cases/${caseId}/`, { signal })
export const getAutomationReports = params => api.get(`${path}reports/`, { params })
export const batchDeleteReports = rows => api.post(path + 'reports/batch-delete/', { ids: rows.map(row => row.id) })
export const getReportCases = id => api.get(`${path}${id}/report/`)
export const getCaseReport = (id, caseId, signal) => api.get(`${path}${id}/report/${caseId}/`, { signal, timeout: 60000 })
export const deleteAutomationTask = id => api.delete(`${path}${id}/`)
export const batchDeleteAutomationTasks = ids => api.post(`${path}batch-delete/`, { ids })
export const getAutomationNodes = () => api.get(`${path}nodes/`)
export const getAutomationModules = params => api.get(`${path}modules/`, { params })
export const previewAutomationTask = data => api.post(`${path}preview/`, data)
export const createAutomationTask = data => api.post(path, data)
export const cancelAutomationTask = id => api.post(`${path}${id}/cancel/`)
export const stopAutomationCase = (id, caseId) => api.post(`${path}${id}/stop-case/`, { case_id: caseId })
export const retryAutomationTask = id => api.post(`${path}${id}/retry/`, { midscene_yaml: true })
export const getCaseYaml = (id, caseId) => api.get(`${path}${id}/yaml/${caseId}/`)
export const getAutomationEvidence = (id, event) => api.get(`${path}${id}/evidence/${event}/`, { responseType: 'blob' })

export const getScriptAssets = params => api.get(path + 'assets/', { params })
export const manageScriptAssets = body => api.post(path + 'assets/', body)

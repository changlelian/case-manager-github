import api from './index'

const path = 'automation/plans/'
const plan = id => `${path}${id}/`

export const getPlans = params => api.get(path, { params })
export const getPlan = id => api.get(plan(id))
export const getPlanOptions = params => api.get(`${path}options/`, { params })
export const createPlan = data => api.post(path, data)
export const updatePlan = (id, data) => api.patch(plan(id), data)
export const deletePlan = (id, revision) => api.delete(plan(id), { params: { revision } })
export const batchDeletePlans = rows => api.post(path + 'batch-delete/', {
  plans: rows.map(({ id, revision }) => ({ id, revision })),
})
export const parsePlan = (id, data) => api.post(`${plan(id)}parse/`, data, { timeout: 180000 })
export const savePlanCase = (id, data) => api.post(`${plan(id)}edit-case/`, data)
export const approvePlan = (id, data) => api.post(`${plan(id)}approve/`, data)

export function planError(error, fallback) {
  const data = error.response?.data
  if (data && typeof data === 'object') return Object.values(data).flat().join('、') || fallback
  return fallback
}

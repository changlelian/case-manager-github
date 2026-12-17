import api from './index'

export const getTestDevices = project => api.get('test-devices/', { params: { project } })
export const createTestDevice = data => api.post('test-devices/', data)
export const updateTestDevice = (id, data) => api.patch(`test-devices/${id}/`, data)
export const deleteTestDevice = id => api.delete(`test-devices/${id}/`)

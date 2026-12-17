import api from './index'

const keysPath = 'external-admin/v1/keys'

export const getExternalKeys = () => api.get(keysPath)
export const issueExternalKey = data => api.post(keysPath, data)
export const deleteExternalKey = id => api.delete(`${keysPath}/${id}`)

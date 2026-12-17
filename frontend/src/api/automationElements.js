import api from './index'

const path = 'automation/elements/'
export const getElements = params => api.get(path, { params })
export const getElementPages = params => api.get(path + 'pages/', { params })
export const toggleElement = (id, enabled) => api.patch(path + id + '/', { enabled })
export const deleteElement = id => api.delete(path + id + '/')

import api from './index'

export const getCustomAssignmentCases = (params) =>
  api.get('custom-assignments/cases/', { params })

export const previewCustomAssignment = (data) =>
  api.post('custom-assignments/preview/', data)

export const confirmCustomAssignment = (data) =>
  api.post('custom-assignments/confirm/', data)

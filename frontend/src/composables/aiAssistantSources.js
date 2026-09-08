const normalizePositiveId = (value) => {
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

const isAdmin = (role) => role === 'admin'

export const getSourceRoute = (source, role) => {
  const id = normalizePositiveId(source?.id)
  if (!id) {
    return null
  }

  switch (source?.kind) {
    case 'test_case':
    case 'execution':
      return { name: 'TestCaseDetail', params: { id } }
    case 'project':
      return { name: 'ProjectTestCaseList', params: { projectId: id } }
    case 'version':
      return { name: 'TestCaseVersionList' }
    case 'activity_log':
      return { name: 'Dashboard' }
    case 'user':
      return isAdmin(role) ? { name: 'UserList' } : null
    case 'notification_setting':
      return isAdmin(role) ? { name: 'NotificationSettings' } : null
    case 'ai_model':
      return isAdmin(role) ? { name: 'AiModelEdit', params: { id } } : null
    default:
      return null
  }
}

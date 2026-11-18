export const selectPage = (current, rows, checked) => {
  const next = new Map(current)
  for (const row of rows) {
    if (checked) next.set(row.id, row)
    else next.delete(row.id)
  }
  return next
}

export const excludeExecuted = (current) => new Map(
  [...current].filter(([, row]) => row.status === 'pending')
)

export const buildPreviewPayload = ({ projectId, versionId, userId, selected, includeExecuted }) => ({
  project_id: Number(projectId),
  version_id: Number(versionId),
  user_id: Number(userId),
  case_ids: [...selected.keys()],
  include_executed: includeExecuted,
})

export const buildAveragePreviewPayload = ({ projectId, versionId, userIds, selected, includeExecuted }) => ({
  project_id: Number(projectId),
  version_id: Number(versionId),
  mode: 'average',
  user_ids: userIds.map(Number),
  case_ids: [...selected.keys()],
  include_executed: includeExecuted,
})

export const averageCounts = (caseCount, memberCount) => {
  if (memberCount <= 0) return []
  const base = Math.floor(caseCount / memberCount)
  const remainder = caseCount % memberCount
  return Array.from({ length: memberCount }, (_, index) => base + (index < remainder ? 1 : 0))
}

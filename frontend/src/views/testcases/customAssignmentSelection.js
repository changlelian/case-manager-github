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

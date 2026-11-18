export const getCasePosition = (scope, caseId) => {
  if (!scope || !Array.isArray(scope.rows)) return null
  const index = scope.rows.findIndex(row => String(row.id) === String(caseId))
  return index < 0 ? null : (scope.page - 1) * scope.pageSize + index + 1
}

export const getAdjacentCase = async (scope, caseId, direction, fetchPage) => {
  if (direction !== -1 && direction !== 1) return null
  const position = getCasePosition(scope, caseId)
  if (position === null) return null
  const targetPosition = position + direction
  if (targetPosition < 1 || targetPosition > scope.total) return null

  const targetPage = Math.floor((targetPosition - 1) / scope.pageSize) + 1
  if (targetPage === scope.page) {
    const row = scope.rows[(targetPosition - 1) % scope.pageSize]
    return row ? { caseId: row.id, scope } : null
  }

  const response = await fetchPage({ ...scope.params, page: targetPage, page_size: scope.pageSize })
  const rows = response.results || []
  const row = rows[(targetPosition - 1) % scope.pageSize]
  if (!row) return null
  return {
    caseId: row.id,
    scope: { ...scope, page: targetPage, rows, total: response.count },
  }
}

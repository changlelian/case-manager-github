export const normalizeAiModelPage = response => {
  if (Array.isArray(response)) {
    return { items: response, total: response.length }
  }

  const items = Array.isArray(response?.results) ? response.results : []
  const total = Number.isFinite(response?.count) ? response.count : items.length
  return { items, total }
}

export const getPageAfterAiModelDeletion = ({ currentPage, pageSize, total }) => {
  const safePageSize = Math.max(1, Number(pageSize) || 1)
  const remainingCount = Math.max(0, Number(total) - 1)
  const lastPage = Math.max(1, Math.ceil(remainingCount / safePageSize))
  return Math.min(Math.max(1, Number(currentPage) || 1), lastPage)
}

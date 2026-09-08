export const normalizeAiModelPage = (response, { currentPage = 1, pageSize = 20 } = {}) => {
  if (Array.isArray(response)) {
    const safePage = Math.max(1, Number(currentPage) || 1)
    const safePageSize = Math.max(1, Number(pageSize) || 1)
    const start = (safePage - 1) * safePageSize
    return {
      items: response.slice(start, start + safePageSize),
      total: response.length,
      isServerPaginated: false,
    }
  }

  const items = Array.isArray(response?.results) ? response.results : []
  const total = Number.isFinite(response?.count) ? response.count : items.length
  return { items, total, isServerPaginated: true }
}

export const getPageAfterAiModelDeletion = ({ currentPage, pageSize, total }) => {
  const safePageSize = Math.max(1, Number(pageSize) || 1)
  const remainingCount = Math.max(0, Number(total) - 1)
  const lastPage = Math.max(1, Math.ceil(remainingCount / safePageSize))
  return Math.min(Math.max(1, Number(currentPage) || 1), lastPage)
}

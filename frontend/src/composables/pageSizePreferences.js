const getStorageKey = key => `page-size:${key}`

export const getPageSizePreference = (storage, key, pageSizes, defaultPageSize) => {
  const savedPageSize = Number(storage.getItem(getStorageKey(key)))

  return Number.isInteger(savedPageSize) && pageSizes.includes(savedPageSize)
    ? savedPageSize
    : defaultPageSize
}

export const setPageSizePreference = (storage, key, pageSize) => {
  storage.setItem(getStorageKey(key), pageSize)
}

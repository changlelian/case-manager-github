export const getVersionLibraryLabel = (category) => (
  category === 'dev_library' ? '执行库' : '基线库'
)

export const getVersionLibraryTagType = (category) => (
  category === 'dev_library' ? 'primary' : 'success'
)

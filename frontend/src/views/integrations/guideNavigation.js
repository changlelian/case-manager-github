export const apiGuidePath = '/integrations/api'
export const apiGuideId = 'api-guide'

export function guideHeadingId(documentId, label) {
  return label ? `${documentId}-${label.trim().replace(/\s+/g, '-')}` : documentId
}

export const apiGuideLanguages = [
  { id: 'python', title: 'Python' },
  { id: 'cpp', title: 'C++' },
  { id: 'csharp', title: 'C#' },
  { id: 'php', title: 'PHP' }
].map(({ id, title }) => ({
  id,
  title,
  path: `${apiGuidePath}/${id}`
}))

export const legacyApiGuideLocations = new Map([
  ...apiGuideLanguages.map(({ title, path }) => [`#${guideHeadingId(apiGuideId, title)}`, { path }]),
  [
    `#${guideHeadingId(apiGuideId, '多语言调用示例')}`,
    { path: apiGuidePath, hash: `#${guideHeadingId(apiGuideId, '设置示例运行参数')}` }
  ]
])

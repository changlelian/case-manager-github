export const groupVersionsByProject = (versions) => {
  const groups = new Map()

  versions.forEach(version => {
    const projectName = version.project_name || '未命名项目'
    if (!groups.has(projectName)) {
      groups.set(projectName, [])
    }
    groups.get(projectName).push(version)
  })

  return Array.from(groups, ([projectName, groupedVersions]) => ({
    projectName,
    versions: groupedVersions,
  }))
}

export const buildHistoryVersionParams = (projectId, library) => ({
  project: projectId,
  category: library,
  page_size: 100,
})

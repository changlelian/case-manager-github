export const getProjectVersions = (projects, projectId, category = '') => {
  const project = projects.find(item => String(item.id) === String(projectId))
  if (!project) return []

  const versions = project.versions || []
  if (!category) return versions

  return versions.filter(version => (
    version.category === category
    || (category === 'case_library' && !version.category)
  ))
}

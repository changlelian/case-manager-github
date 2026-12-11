const libraryLabels = {
  dev_library: '执行库',
  case_library: '基线库',
}

export const toProjectNavigationItems = (projects, library) => (
  projects.map(project => ({
    id: String(project.id),
    name: project.name,
    versionCount: (project.versions || []).filter(version => (
      !library || (version.category || 'case_library') === library
    )).length,
  }))
)

export const toTestCaseVersionRows = (projects, library) => (
  projects.flatMap(project => (
    (project.versions || []).filter(version => (
      !library || (version.category || 'case_library') === library
    )).map(version => {
      const library = version.category || 'case_library'

      return {
        versionId: version.id,
        versionName: version.name,
        projectId: project.id,
        projectName: project.name,
        library,
        libraryLabel: libraryLabels[library] || '基线库',
        status: version.status,
        releaseDate: version.release_date,
        caseCount: version.case_count ?? '—',
      }
    })
  ))
)

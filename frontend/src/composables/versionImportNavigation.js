import { getVersionLibraryLabel } from './versionLibraryLabels.js'

export const buildVersionImportDestination = (version) => {
  const library = version.category === 'dev_library' ? 'dev_library' : 'case_library'
  const versionName = [version.project_name, getVersionLibraryLabel(library), version.name]
    .filter(Boolean)
    .join(' · ')

  return {
    name: 'ProjectTestCaseList',
    params: { projectId: String(version.project) },
    query: {
      version: String(version.id),
      library,
      versionName,
    },
  }
}

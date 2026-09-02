export const toDashboardProjectOptions = (projects) => [
  { label: '全部项目', value: 'all' },
  ...(projects || []).map(project => ({
    label: project.name,
    value: String(project.id),
  })),
]

export const buildDashboardChartParams = (projectId, logRange) => ({
  ...(projectId && projectId !== 'all' ? { project: String(projectId) } : {}),
  log_range: logRange,
})

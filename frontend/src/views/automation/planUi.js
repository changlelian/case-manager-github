export const failureStrategies = {
  continue: '保留当前环境',
  restart: '重启软件后继续',
  retry: '重启后重试本条',
  stop: '停止执行任务',
}

export const planStates = {
  draft: { label: '草稿', type: 'info' },
  review: { label: '待审核', type: 'warning' },
  approved: { label: '已审核', type: 'success' },
  stale: { label: '待更新', type: 'danger' },
}

export function executionVersions(projects, projectId) {
  return (projects.find(item => item.id === projectId)?.versions ?? [])
    .filter(item => item.category === 'dev_library')
}

export function planModuleName(row) {
  return row.module?.trim() || '未分模块'
}

// Group only for navigation. Parsing and approval keep the original plan order.
export function planModuleTree(rows) {
  const modules = new Map()
  for (const row of rows) {
    const name = planModuleName(row)
    if (!modules.has(name)) modules.set(name, { id: name, title: name, children: [] })
    modules.get(name).children.push(row)
  }
  return [...modules.values()]
}

export const states = {
  new: '新发现', pending: '待验证', verified: '已验证', conflict: '存在冲突', invalid: '已失效',
}
export const stateType = { new: 'info', pending: 'warning', verified: 'success', conflict: 'danger', invalid: 'danger' }
export const controlLabels = {
  Button: '按钮', Edit: '输入框', MenuItem: '菜单项', TabItem: '标签页', ListItem: '列表项',
  TreeItem: '树节点', CheckBox: '复选框', RadioButton: '单选框', ComboBox: '下拉框', Hyperlink: '链接',
  SplitButton: '拆分按钮', Slider: '滑块',
}

export function pageTree(pages) {
  const groups = new Map()
  const nodes = new Map(pages.map(p => [p.id, { ...p, label: p.name, children: [] }]))
  for (const node of nodes.values()) {
    const group = JSON.stringify([node.project, node.version, node.node, node.module])
    if (!groups.has(group)) groups.set(group, {
      id: group, label: node.module || '未分模块', children: [], group: true,
      detail: [node.project_name, node.version_name, node.node_name].join(' · '),
    })
    const parent = nodes.get(node.parent)
    if (parent) parent.children.push(node)
    else groups.get(group).children.push(node)
  }
  return [...groups.values()]
}

export function pagePath(pages, item) {
  const chain = []
  const byId = new Map(pages.map(p => [p.id, p]))
  const seen = new Set()
  while (item && !seen.has(item.id)) {
    chain.unshift(item.name)
    seen.add(item.id)
    item = byId.get(item.parent)
  }
  return chain.join(' / ')
}

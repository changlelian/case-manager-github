export const defaultGoal = '检查当前模块的界面显示、状态一致性和异常提示。'

export function explorationRows(names, existing) {
  const byName = new Map(existing.map(row => [row.module, row]))
  return names.map(module => byName.get(module) ?? { module, enabled: false, goal: '', controls: '', rounds: 3 })
}

export function explorationSpecs(rows) {
  return rows.filter(row => row.enabled).map(({ module, goal, controls, rounds }) => ({
    module, goal: goal.trim() || defaultGoal, targets: controls.split(/[，,、\n]/).map(name => name.trim()).filter(Boolean), rounds,
  }))
}

export function explorationError(specs) {
  if (specs.length > 50) return '一次任务最多可探索 50 个模块。'
  for (const spec of specs) {
    const label = '「' + spec.module + '」'
    if (!spec.goal) return label + '请填写探索目标。'
    if (spec.targets.length > 5) return label + '最多允许 5 个控件。'
    if (new Set(spec.targets).size !== spec.targets.length) return label + '控件名称不能重复。'
    if (spec.targets.some(name => !/^[\w一-鿿 ()（）-]{1,40}$/.test(name))) return label + '请填写控件名称，每个最多 40 个字。'
    if (!Number.isInteger(spec.rounds) || spec.rounds < 1 || spec.rounds > 5) return label + '探索轮次应为 1 至 5 的整数。'
  }
  return ''
}

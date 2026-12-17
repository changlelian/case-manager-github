// Model output is a suggestion, never an input command. Resolve all picker
// spellings to the same guarded list operation, never to a generic tap.
const dropdownKinds = new Set(['picker', 'dropdown', 'list'])
const navigationKinds = new Set(['page', 'menu', 'tab', 'refresh'])
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value)
const only = (value, fields) => Object.keys(value).every(key => fields.includes(key))
const invalid = reason => ({ feedback: reason })
const kindName = kind => typeof kind === 'string' && /^[a-zA-Z_-]{1,24}$/.test(kind) ? kind : '未知类型'

export function listCondition(text, goal) {
  return Boolean(goal && (/列表|清单|下拉|总数/.test(text) || (goal.selected && text.includes(goal.selected))))
}

export function decodePreparationAction(response, preparation, rules, checks) {
  const { next, picker } = response
  const { goal, snapshot, plan, targets } = preparation
  if (targets) {
    return Number.isInteger(next) && next > 0 && next <= targets.length ? { next: targets[next - 1] } : {}
  }
  const pending = id => Number.isInteger(id) && rules[id - 1]?.field === 'preconditions' &&
    checks.some(check => check.id === id && check.status !== 'pass')
  const scan = goal && !snapshot
  // Some models also propose the adjacent command menu. Ignore this extra
  // suggestion. Conflicting dropdown labels must be clarified before acting.
  const fromPicker = scan && picker != null
  const action = fromPicker ? picker : next
  if (action == null) return {}
  if (!object(action)) return invalid('请只返回单个操作对象，不要返回序号、命令或数组。')
  const { condition_id: id, kind } = action
  if (plan && !fromPicker && kind === 'wait' && pending(id) &&
      checks.find(check => check.id === id).status === 'uncertain' && only(action, ['condition_id', 'kind'])) {
    return { next: '等待页面加载', condition: rules[id - 1].text, kind }
  }
  if (!only(action, ['condition_id', 'kind', 'label']) || typeof action.label !== 'string' || !action.label.trim()) {
    return invalid('操作字段无效。仅返回 kind、label 和对应的 condition_id，不得附加坐标、参数或指令。')
  }
  const label = action.label.trim()
  if (fromPicker || dropdownKinds.has(kind)) {
    if (!goal || !['select', 'read'].includes(goal.mode)) {
      return invalid('本条用例没有获准读取的业务列表。不要建议下拉框操作。')
    }
    if (fromPicker && dropdownKinds.has(next?.kind) &&
        (typeof next.label !== 'string' || next.label.trim() !== label)) {
      return invalid('两个下拉框建议的名称不一致，请只返回当前值对应的 picker。')
    }
    if ((!fromPicker || id !== undefined) && (!pending(id) || !listCondition(rules[id - 1].text, goal))) {
      return invalid('列表操作须对应未满足的用例列表条件，请核对 condition_id。')
    }
    if (fromPicker && kind === 'collapse') return { next: label, kind }
    if (!dropdownKinds.has(kind)) return invalid('picker.kind 只能是 list 或 collapse。')
    return { next: label, kind: 'dropdown', sourceKind: kind,
      condition: id === undefined ? undefined : rules[id - 1].text }
  }
  if (!navigationKinds.has(kind)) {
    return invalid('不支持的操作类型「' + kindName(kind) + '」。请按允许的格式重新规划，无法安全操作时返回 null。')
  }
  if (!pending(id)) return invalid('请将 condition_id 指向尚未满足的用例前置条件。')
  return { next: label, condition: rules[id - 1].text, kind }
}

import { createHash } from 'node:crypto'
import { waitForUi } from './ui-wait.mjs'

const digest = text => createHash('sha256').update(text).digest('hex')
const buttons = new Set(['Button', 'MenuItem', 'TabItem', 'ListItem', 'TreeItem', 'Hyperlink', 'SplitButton'])

// The bridge keeps all native handles and values local. Coordinates and the
// generation/index pair are ephemeral and never included in a saved selector.
function matching(rows, selector) {
  if (!selector?.id && !selector?.label) return []
  let matches = rows.filter(row => row.role === selector.role)
  for (const key of ['id', 'label', 'parent']) {
    if (selector[key]) matches = matches.filter(row => row[key] === selector[key])
  }
  return matches
}

export function resolveControl(rows, selector) {
  const matches = matching(rows, selector)
  if (matches.length === 1 && matches[0].enabled) return matches[0]
}

function selectorFor(rows, row) {
  if (!row?.enabled) return
  const selector = { role: row.role }
  for (const key of ['id', 'label', 'parent']) if (row[key]) selector[key] = row[key]
  if (resolveControl(rows, selector) === row) return selector
}

export function atPoint(rows, center) {
  if (!Array.isArray(center) || center.length !== 2 || !center.every(Number.isFinite)) return
  const [x, y] = center
  const hits = rows.filter(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
  if (hits.length === 1) return hits[0]
}

const aliases = {
  工件库管理: ['工件库管理 v', '工件库管理 ▼', '工件库管理 ▾'],
  工件库名称: ['请输入工件库名称', '库名'],
  操作员: ['请输入操作员'],
  备注: ['请输入备注'],
  备注信息: ['备注', '请输入备注', '请输入备注信息', '可填写适用工位、焊缝类型或班组说明'],
}
function named(row, name) {
  return [name, ...(row.role === 'Edit' ? ['请输入' + name] : []),
    ...(Object.hasOwn(aliases, name) ? aliases[name] : [])].some(text => row.label === digest(text))
}

const staticLabels = new Map()
for (const name of ['工件库管理', '新增工件库', '工件库名称', '操作员', '备注信息', '确定', '取消', '关闭', '保存',
  '删除', '编辑', '工件库', '查询', '设置', '连接', '断开连接', '编辑当前工件库', '复制工件库',
  '删除当前工件库', '当前工件库下拉框']) {
  for (const text of [name, ...(aliases[name] ?? [])]) staticLabels.set(digest(text), name)
}

// Only recognized captions or filtered, provider-confirmed hints can be shown.
export function caption(row) {
  if (!row?.label) return
  return staticLabels.get(row.label) ??
    (row.hint && /^[一-鿿]{2,24}$/.test(row.hint) && named(row, row.hint) ?
      (row.role === 'Edit' ? row.hint.replace(/^请输入/, '') : row.hint) : undefined)
}

export async function observe(device, signal, perform) {
  const traces = []
  if (!device.controls) return { result: await perform(), traces }
  device.observeAction = async (type, param) => {
    const before = await device.controls(signal)
    const target = atPoint(before, param?.locate?.center)
    const trace = { type, before, target }
    return async () => {
      if (target?.role === 'Edit' && type === 'Input' && typeof param.value === 'string') {
        trace.verified = await device.controlValue(target, param.value, signal)
      }
      traces.push(trace)
    }
  }
  let result
  try { result = await perform() } finally { delete device.observeAction }
  if (traces.length) {
    const last = traces.at(-1)
    if (last.type === 'Tap' && last.target) last.after = await device.controls(signal)
    traces.forEach((trace, i) => {
      if (traces[i + 1]) trace.after = traces[i + 1].before
    })
  }
  return { result, traces }
}

export function observedControl(trace) {
  return trace && selectorFor(trace.before, trace.target)
}

export function learnControl(action, trace, next) {
  const control = observedControl(trace)
  if (!control) return
  if (action.kind === 'input') {
    if (control.role === 'Edit' && trace.verified) return { control }
    return
  }
  if (!buttons.has(control.role) || !trace.after?.length) return
  if (control.label && !named(control, action.name)) return
  // A click may be replayed only when we can check for a newly available
  // control. Prefer the actual next target or a known form entry point.
  const expected = { 工件库管理: '新增工件库', 新增工件库: '工件库名称' }[action.name]
  const candidates = []
  for (const row of trace.after) {
    if (!row.enabled || !(buttons.has(row.role) || row.role === 'Edit')) continue
    const state = selectorFor(trace.after, row)
    if (state && !matching(trace.before, state).some(r => r.enabled)) candidates.push({ row, state })
  }
  const chosen = candidates.find(c => expected && named(c.row, expected)) ??
    candidates.find(c => next?.target === c.row) ??
    (candidates.length === 1 ? candidates[0] : undefined)
  if (chosen) return { control, state: chosen.state }
}

// undefined = no UIA match (visual fallback allowed), 'conflict' = visible
// contradiction (re-plan), false = dispatched but unconfirmed, true = verified.
export async function replayControl(action, locator, device, signal, live, onTransition) {
  const { control, state } = locator ?? {}
  if (!control || !device.controls || locator.observe) return
  const input = action.kind === 'input'
  if (input ? control.role !== 'Edit' : !buttons.has(control.role) || !state) return
  signal.throwIfAborted()
  const rows = live ?? await device.controls(signal)
  const candidates = matching(rows, control)
  if (!candidates.length) return
  const [row] = candidates
  if (candidates.length !== 1 || !row.enabled ||
      atPoint(rows, [row.x + row.w / 2, row.y + row.h / 2]) !== row) return 'conflict'
  if (!input && (matching(rows, state).some(r => r.enabled) || (row.label && !named(row, action.name)))) return 'conflict'
  signal.throwIfAborted()
  const accepted = await device.guardAction?.(input ? 'Input' : 'Tap', {
    locate: { center: [row.x + row.w / 2, row.y + row.h / 2], description: action.name },
    value: action.value,
  }, { native: row, replay: action })
  signal.throwIfAborted()
  const sent = await device.activateControl(row, action, signal)
  accepted?.(Boolean(sent))
  if (!sent) return 'conflict'
  return waitForUi(signal, async () => {
    const after = input ? undefined : await device.controls(signal)
    const ok = input ? await device.controlValue(row, action.value, signal) : resolveControl(after, state)
    if (ok) {
      if (after) onTransition?.(after)
      return true
    }
    return false
  })
}

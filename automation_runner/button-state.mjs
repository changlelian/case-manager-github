import { createHash } from 'node:crypto'

// Only extract standalone, unconditional state clauses. A quoted field value,
// the availability of a service, or a conditional branch is not a button test.
const state = /^(?:按钮\s*)?(?:仍然|仍|已|保持|恢复|变为|处于|为|应为|呈)?\s*(禁用|置灰|灰显|不可用|不可点击|不可点|不能点击|无法点击|启用|可用|可点击|可点)(?:状态)?$/
const enabled = new Set(['启用', '可用', '可点击', '可点'])
const quoted = /^(?:底部|下方)?(?:按钮)?\s*[“「【"‘']([^”」】"’']{1,64})[”」】"’']\s*(.+)$/
const named = /^([\p{L}\d_-]{1,32})按钮\s*(.+)$/u

function buttonClause(clause) {
  const names = []
  let match = quoted.exec(clause) ?? named.exec(clause)
  while (match && match[1].trim()) {
    names.push(match[1].trim())
    const tail = match[2]
    const value = state.exec(tail.replace(/^(?:均|都)\s*/, ''))
    if (value) return names.map(button => ({ button, enabled: enabled.has(value[1]) }))
    if (!/^[和及、与]/.test(tail)) break
    match = quoted.exec(tail.slice(1))
  }
}

export function splitButtonChecks(text) {
  if (/如果|假如|若|或|当.+时|仅在|只要|则/.test(text)) return [{ text }]
  const parts = text.replace(/^(?:\d{1,3}(?:[、)）]|[.．](?!\d))|[（(]\d{1,3}[)）])\s*/, '')
    .split(/(?<=[，,。；;\n])/u)
  const buttons = []
  let rest = ''
  for (const part of parts) {
    const clause = part.trim().replace(/[，,。；;.]$/, '').trim()
    const checks = buttonClause(clause)
    if (checks) buttons.push(...checks)
    else rest += part
  }
  if (!buttons.length) return [{ text }]
  rest = rest.trim().replace(/[，,；;]$/, '')
  return rest ? [{ text: rest }, ...buttons] : buttons
}

// Save only hashed captions and explicit booleans, never handles or input
// values. Keep ambiguous names unresolved even if both controls agree.
export async function readButtonStates(device, expected, signal) {
  if (!device?.controls || !/禁用|置灰|灰显|可用|可点|能点击|法点击|启用/.test(expected)) return
  signal.throwIfAborted()
  const rows = await device.controls(signal, { evidence: true })
  signal.throwIfAborted()
  const states = new Map()
  for (const { role, label, enabled } of rows) {
    if (!label || (role !== 'Button' && role !== 'SplitButton')) continue
    states.set(label, states.has(label) || typeof enabled !== 'boolean' ? undefined : enabled)
  }
  return states
}

export function nativeState(frame, button) {
  return frame?.buttons?.get(createHash('sha256').update(button).digest('hex'))
}

const sources = { text: '文字', icon: '图标', opacity: '透明度', comparison: '相邻按钮对比' }
const describe = value => value ? '可用' : '禁用'

export function buttonVerdict(part, frame, cues) {
  const name = '「' + part.button + '」'
  const native = nativeState(frame, part.button)
  let observed = native
  let source = 'Windows 控件 IsEnabled=' + native
  if (native === undefined) {
    const keys = Object.keys(sources).filter(k => ['enabled', 'disabled'].includes(cues?.[k]))
    // A colored background alone says nothing about interactivity.
    if (!frame || keys.length < 2 || !keys.some(k => k === 'text' || k === 'icon') ||
        !keys.every(k => cues[k] === cues[keys[0]])) {
      return { status: 'uncertain', actual: name + '状态识别不确定，缺少唯一的控件状态或一致的视觉证据。' }
    }
    observed = cues[keys[0]] === 'enabled'
    source = '视觉核对（' + keys.map(k => sources[k]).join('、') + '）'
  }
  return { status: observed === part.enabled ? 'pass' : 'fail',
    actual: name + '预期' + describe(part.enabled) + '，' + source + '，实际' + describe(observed) + '。' }
}

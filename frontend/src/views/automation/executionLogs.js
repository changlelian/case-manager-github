import { planModuleName } from './planUi.js'

export const taskLogKey = 'task'

export function interruptionReason(report) {
  if (report?.status !== 'interrupted') return ''
  const reason = report.message?.trim() || report.events?.findLast(event => event.step === '执行中断')?.actual
  if (reason === 'fetch failed') return '执行器请求平台失败，旧版日志未记录具体原因。请核对执行器与平台的连接。'
  return reason || '执行器未回传中断原因，请查看任务日志和节点终端。'
}

export function logLocation(report) {
  return [report.project_name, report.version_name, report.node_name, report.android_package || report.windows_app]
    .filter(Boolean).join(' · ')
}

export function isLogIssue(row) {
  return ['failed', 'error', 'blocked', 'uncertain', 'incomplete'].includes(row.status)
}

// A recovery attempt is intermediate evidence, not the verdict of the case.
export function preparationEventLabel(event) {
  if (event.outcome === 'passed' && event.step === '前置条件 · 指令解析') {
    return event.actual?.includes(' → ') ? '已转换' : '已解析'
  }
  if (event.outcome !== 'uncertain') return ''
  if (event.step === '前置条件 · 重新规划') return '重新规划'
  if (event.step === '前置条件 · 控件复核') return '复核中'
  if (event.step?.startsWith('前置条件 · 列表重试')) return '重试中'
  if (/^前置条件(初检|复查| · 等待加载)/.test(event.step)) return '待准备'
  return ''
}

export const caseStatusLabels = {
  passed: '通过', failed: '断言失败', uncertain: '无法确认', blocked: '阻塞', error: '执行异常',
  pending: '待执行', incomplete: '无结果', unstarted: '未执行',
  running: '执行中', cancelling: '停止中', stopped: '已停止',
}

// Task events have no case ID. Titles and modules are not unique within a run.
export function groupExecutionLogs(report) {
  const task = { id: taskLogKey, title: '任务日志', events: [] }
  const explorations = (report?.explorations ?? []).map((spec, i) => ({
    ...spec, id: 'explore-' + (i + 1), title: '自主探索 · ' + spec.module, events: [],
  }))
  const cases = new Map((report?.cases ?? []).map(item => [item.id, { ...item, events: [] }]))
  return appendExecutionEvents({ task, explorations, cases }, report, report?.events ?? [])
}

// Index new events once. Keep existing arrays and case rows stable for the open drawer.
export function appendExecutionEvents(groups, report, events) {
  const { task, explorations, cases } = groups
  const add = (list, event) => {
    if (list.length && list.at(-1).sequence > event.sequence) {
      list.splice(list.findIndex(e => e.sequence > event.sequence), 0, event)
    } else list.push(event)
  }
  for (const event of events) {
    if (event.exploration && explorations[event.exploration - 1]) {
      add(explorations[event.exploration - 1].events, event)
      continue
    }
    if (event.case_id == null) {
      add(task.events, event)
      continue
    }
    if (!cases.has(event.case_id)) {
      cases.set(event.case_id, { id: event.case_id, title: '历史用例', events: [] })
    }
    const item = cases.get(event.case_id)
    add(item.events, event)
    if (event.is_result) item.result = event.outcome
  }
  const rows = groups.rows?.length === cases.size ? groups.rows : [...cases.values()]
  const live = ['queued', 'running', 'cancelling'].includes(report?.status)
  const active = live ? cases.get(report.current_case_id) : undefined
  for (const item of rows) {
    item.status = item.result || (item === active
      ? (report.stop_case_requested || report.status === 'cancelling' ? 'cancelling' : 'running')
      : item.events.length ? 'incomplete' : live ? 'pending' : 'unstarted')
  }
  const exploring = live && !active && explorations.find(item => item.events.length &&
    !['探索结束', '探索中止', '跳过探索'].includes(item.events.at(-1).step))
  return Object.assign(groups, { rows, active, exploring })
}

export function selectLogGroup({ task, rows, active, explorations, exploring }, selectedId) {
  if (selectedId === taskLogKey) return task
  const exploration = explorations.find(item => item.id === selectedId)
  if (exploration) return exploration
  const selected = rows.find(item => item.id === selectedId)
  if (selected || active) return selected || active
  if (exploring) return exploring
  // If the environment check failed, the only useful evidence is in the task log.
  return rows.find(item => item.events.length) ?? (task.events.length ? task : rows[0] ?? task)
}

export function matchingLogCases(rows, query) {
  const text = query.trim().toLowerCase()
  return text ? rows.filter(item =>
    ('#' + item.id + ' ' + item.title + ' ' + planModuleName(item)).toLowerCase().includes(text)) : rows
}

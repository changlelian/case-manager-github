import { preparationEventLabel } from './executionLogs.js'

export const outcomeLabels = { passed: '通过', failed: '失败', uncertain: '无法确认', blocked: '阻塞', error: '异常', stopped: '已停止' }

export function replayInfo(data) {
  if (!data.events) return { label: '', playable: true }
  const frames = data.events.map(e => e.image).filter(Boolean)
  if (!frames.length) return { label: '本次未保存截图，仅可查看步骤记录', playable: false }
  if (new Set(frames).size === 1) {
    return { label: frames.length === 1 ? '仅保存了 1 张截图' : '所有截图画面相同，仅可查看静态画面', playable: false }
  }
  return { label: `日志回放 · ${frames.length} 张步骤截图`, playable: true }
}

// Same Log/Screenshot structure as Midscene's recordToReport. Historical
// events have no model calls or click coordinates, so only replay their evidence.
function replay(events, version, exploration) {
  if (!events.length) throw new Error('没有可回放的步骤')
  return {
    sdkVersion: version,
    modelBriefs: [],
    executions: events.map(event => {
      const { time, sequence, actual, expected, outcome } = event
      const preparing = preparationEventLabel(event)
      const failed = exploration ? outcome === 'error' : !preparing && ['failed', 'uncertain', 'error'].includes(outcome)
      const label = exploration ? (event.step === '跳过探索' ? '已跳过' :
        { passed: '已记录', uncertain: '待确认', error: '已中止' }[outcome]) : preparing || outcomeLabels[outcome]
      const content = [expected && (exploration ? '探索目标　' : '预期　') + expected,
        actual && (exploration ? '记录　' : '实际　') + actual].filter(Boolean).join('\n')
      return {
        id: 'event-' + sequence, logTime: time,
        name: `Log - ${sequence}. ${event.step} · ${label}`,
        description: content,
        tasks: [{
          taskId: 'task-' + sequence, type: 'Log', subType: 'Screenshot',
          status: failed ? 'failed' : ['stopped', 'blocked'].includes(outcome) ? 'cancelled' : 'finished',
          errorMessage: failed ? actual : undefined,
          timing: { start: time, end: time, cost: 0 },
          param: { content },
          recorder: event.image ? [{
            type: 'screenshot', ts: time, description: event.step,
            screenshot: { base64: 'data:image/jpeg;base64,' + event.image, capturedAt: time },
          }] : [],
        }],
      }
    }),
  }
}

export async function reportDocument(template, version, data, title) {
  const dump = data.executions ? data : replay(data.events, version, data.exploration)
  if (!dump.executions?.length) throw new Error('缺少报告数据')
  const tasks = dump.executions.flatMap(e => e.tasks)
  const screenshot = t => t.uiContext?.screenshot ?? t.recorder?.find(r => r.screenshot?.base64)?.screenshot
  const pictured = tasks.find(t => screenshot(t)?.base64)
  // Midscene needs shotSize to construct the player even for logs with screenshots.
  if (pictured && !tasks.some(t => t.uiContext?.shotSize?.width && t.uiContext.shotSize.height)) {
    const shot = screenshot(pictured)
    if (/^data:image\/(jpeg|png|webp);base64,/.test(shot.base64)) {
      const image = new Image()
      image.src = shot.base64
      await image.decode().catch(() => {})
      if (image.naturalWidth) {
        pictured.uiContext = { ...pictured.uiContext, shotSize: { width: image.naturalWidth, height: image.naturalHeight } }
      }
    }
  }
  const focus = tasks.find(t => t.status === 'failed' && t.recorder?.length) || pictured || tasks[0]
  const anchor = typeof focus?.taskId === 'string' && /^[\w-]+$/.test(focus.taskId) ? '#task-' + focus.taskId : ''
  const json = JSON.stringify({ ...dump, groupName: title }).replaceAll('<', '\\u003c')
  const csp = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; worker-src blob:; base-uri 'none'; form-action 'none'"
  // The SDK reads view preferences at startup. An opaque sandbox has no storage,
  // so supply a disposable store without giving it access to the app's origin.
  const preferences = `<script>(() => {
    for (const key of ['localStorage', 'sessionStorage']) {
      const map = new Map()
      Object.defineProperty(window, key, { value: {
        getItem: k => map.get(k) ?? null, setItem: (k,v) => map.set(k,String(v)),
        removeItem: k => map.delete(k), clear: () => map.clear(),
        get length() { return map.size }, key: i => [...map.keys()][i] ?? null
      } })
    }
    // Resolve the viewer's task fragments relative to this sandbox, not its parent.
    const replace = history.replaceState.bind(history)
    history.replaceState = (state, title, url) => {
      if (typeof url === 'string' && url.startsWith('#')) {
        replace(state, title, location.href.split('#')[0] + url)
      }
    }
    if ('${anchor}') history.replaceState(null, '', '${anchor}')
  })()</script>`
  const playable = !!pictured && replayInfo(data).playable
  const playerStyles = `<style>
    .page-nav-toolbar button[aria-label="Replay all tasks"] {
      display: ${playable ? 'inline-flex' : 'none'} !important; color: white !important;
      background: #337ecc !important; width: auto !important; gap: 4px; white-space: nowrap
    }
    button[aria-label="Replay all tasks"]::after { content: '播放全部'; font-size: 12px }
    .replay-all-mode-wrapper .control-bar { opacity: 1 !important; pointer-events: auto !important }
  </style>`
  const html = template.replace('<head>', `<head><meta http-equiv="Content-Security-Policy" content="${csp}">${preferences}${playerStyles}`)
  // The SDK reads the last dump tag. Keep replacement patterns in prompts literal.
  const end = html.lastIndexOf('</html>')
  return html.slice(0, end) + `<script type="midscene_web_dump" data-group-id="run">${json}</script>` + html.slice(end)
}

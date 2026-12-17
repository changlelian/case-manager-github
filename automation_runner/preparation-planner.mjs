import sharp from 'sharp'
import { createHash } from 'node:crypto'
import { inspectPoint } from './guarded-tap.mjs'

// Frame differences are only a hint for the next plan, never evidence of a
// satisfied precondition. Downsampling ignores cursor blinks and the clock.
async function changed(before, after) {
  if (before.equals(after)) return false
  const sample = image => sharp(image).resize(96, 54, { fit: 'fill' }).greyscale().raw().toBuffer()
  const [a, b] = await Promise.all([sample(before), sample(after)])
  let different = 0
  for (let i = 0; i < a.length; i++) if (Math.abs(a[i] - b[i]) > 16) different++
  return different > a.length * 0.005
}

// One bounded memory per case. Never authorize an action from the history.
export class PreparationPlanner {
  history = []
  attempts = new Map()
  avoid = new Set()
  stalled = 0
  replans = 0
  maxReplans = 3
  waits = 0

  constructor(seconds) {
    this.end = Date.now() + seconds * 1000
  }

  context(budget) {
    const feedback = this.feedback
    this.feedback = undefined
    return {
      recent: this.history.slice(-6), avoid: [...this.avoid],
      feedback, replansLeft: this.maxReplans - this.replans,
      clicksLeft: budget.limit - budget.clicks, secondsLeft: Math.max(0, Math.ceil((this.end - Date.now()) / 1000)),
      waitsLeft: 3 - this.waits, changeRoute: this.stalled >= 2 || this.history.at(-1)?.refused === true,
    }
  }

  reject(kind, label) {
    if (kind === 'wait' && this.waits >= 3) return '已达到等待复查上限。'
    if ((this.attempts.get(label) ?? 0) >= 3) return '「' + label + '」已尝试三次。'
    if (this.avoid.has(label)) return '「' + label + '」没有进展，请改用其他入口。'
    if (!['refresh', 'wait'].includes(kind) && this.history.at(-1)?.label === label) return '不能连续点击同一入口「' + label + '」。'
    return ''
  }

  decline(kind, label, reason) {
    if (this.replans >= this.maxReplans) return false
    this.replans++
    this.feedback = reason
    // A format error says nothing about the control. Let the model return
    // the same label in a corrected proposal, without dispatching any input.
    if (label) this.avoid.add(label)
    this.history.push({ kind, label, refused: Boolean(label), reason })
    return true
  }

  async observe(kind, label, before, after) {
    if (kind === 'wait') this.waits++
    else this.attempts.set(label, (this.attempts.get(label) ?? 0) + 1)
    const moved = await changed(before, after)
    this.history.push({ kind, label, screenChanged: moved })
    this.stalled = moved ? 0 : this.stalled + 1
    if (this.stalled >= 2) {
      for (const item of this.history.slice(-2)) this.avoid.add(item.label)
      return '连续两次画面无明显变化，重新规划，改用其他入口'
    }
    return moved ? '画面已变化，复查前置条件' : '画面无明显变化，复查前置条件'
  }
}

// Prefer the unique native label. Still require the same independent visual
// gate and stale-frame checks as a location proposed by Midscene.
export async function navigationPoint(env, spec) {
  const rows = await env.device.controls?.(env.signal) ?? []
  const hash = createHash('sha256').update(spec.name).digest('hex')
  const matches = rows.filter(r => r.enabled && r.label === hash &&
    ['Button', 'MenuItem', 'TabItem', 'TreeItem'].includes(r.role))
  const row = matches.length === 1 && matches[0]
  return inspectPoint(env, spec, row ? [row.x + row.w / 2, row.y + row.h / 2] : undefined)
}

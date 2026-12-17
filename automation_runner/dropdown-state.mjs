import sharp from 'sharp'
import { caption } from './control-locator.mjs'

// The work-library picker exposes a Button without ExpandCollapsePattern.
// Inspect just the chevron inside its live UIA rectangle, never the adjacent
// management button. Reject blobs, flat marks and asymmetric glyphs.
export async function pickerArrow(frame, row) {
  if (row?.role !== 'Button' || caption(row) !== '当前工件库下拉框') return
  const { x, y, w, h } = row
  if (![x, y, w, h].every(Number.isInteger) || h < 26 || w < 2 * h) return
  const image = sharp(Buffer.from(frame.split(',').at(-1), 'base64'))
  const { width, height } = await image.metadata()
  if (x < 0 || y < 0 || x + w > width || y + h > height) return
  const size = Math.round(h / 2)
  const data = await image.extract({
    left: x + w - Math.round(h * 0.63), top: y + Math.round(h / 4), width: size, height: size,
  }).greyscale().raw().toBuffer()
  const background = data[0]
  const points = []
  for (let col = 0; col < size; col++) {
    const ys = []
    for (let r = 0; r < size; r++) {
      if (Math.abs(data[r * size + col] - background) > 50) ys.push(r)
    }
    if (!ys.length) continue
    if (ys.at(-1) - ys[0] > h * 0.12 || (points.length && col !== points.at(-1).x + 1)) return
    points.push({ x: col, y: (ys[0] + ys.at(-1)) / 2 })
  }
  const n = points.length
  if (n < Math.max(5, h * 0.12) || n > h * 0.33) return
  const mid = (n - 1) / 2
  const tip = points[Math.floor(mid)].y
  const slope = ((points[0].y + points.at(-1).y) / 2 - tip) / mid
  if (Math.abs(slope) < 0.45 || Math.abs(slope) > 1.3) return
  if (points.some((p, i) => Math.abs(p.y - tip - Math.abs(i - mid) * slope) > Math.max(1, h * 0.025))) return
  return slope > 0 ? 'up' : 'down'
}

// An isolated model boolean is never sufficient to click. A recent list read
// is usable only for this exact, unchanged popup within the same preparation.
export function dropdownState({ native, arrow, gate, sameList = false }) {
  const open = source => ({ state: 'expanded', source })
  const closed = source => ({ state: 'collapsed', source })
  const unknown = { state: 'unknown', source: '无法核实箭头方向与选项列表状态' }
  const visible = gate.optionsVisible === true
  const hidden = gate.optionsVisible === false
  if (native === true) {
    if (arrow === 'down' || (hidden && gate.arrow === 'down')) return unknown
    return open('Windows 控件属性')
  }
  if (native === false) {
    if (sameList || arrow === 'up' || gate.arrow === 'up' || visible) return unknown
    return closed('Windows 控件属性')
  }
  if (sameList) {
    if (arrow === 'down') return unknown
    return open('刚读取的选项列表仍在原位')
  }
  if (arrow === 'up') return hidden ? unknown : open('控件展开箭头')
  if (arrow === 'down') {
    if (visible || gate.arrow === 'up' || gate.expanded === true) return unknown
    if (hidden || gate.expanded === false) return closed('控件收起箭头与画面')
    return unknown
  }
  if (visible && gate.arrow !== 'down' && (gate.arrow === 'up' || gate.expanded === true)) {
    return open('画面中的选项列表')
  }
  if (hidden && gate.arrow !== 'up' && (gate.arrow === 'down' || gate.expanded === false)) {
    return closed('画面中未展开选项')
  }
  return unknown
}

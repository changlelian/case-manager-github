import { waitForUi } from './ui-wait.mjs'
import sharp from 'sharp'
import { createHash } from 'node:crypto'

const hash = input => createHash('sha256').update(input).digest('hex')
const pixels = data => sharp(Buffer.from(data.split(',').at(-1), 'base64'))
// Compare two live frames locally just before sending a gesture.
async function layout(data) {
  const gray = await pixels(data).resize(33, 16, { fit: 'fill' }).greyscale().raw().toBuffer()
  const bits = Buffer.alloc(64)
  for (let i = 0; i < 512; i++) {
    const p = i + Math.floor(i / 32)
    if (gray[p] > gray[p + 1] + 3) bits[i >> 3] |= 1 << (i % 8)
  }
  return bits.toString('hex')
}

function similar(first, second) {
  if (!/^[a-f0-9]{128}$/.test(first) || !/^[a-f0-9]{128}$/.test(second)) return false
  let diff = BigInt('0x' + first) ^ BigInt('0x' + second)
  for (let n = 0; diff; n++) {
    if (n >= 10) return false
    diff &= diff - 1n
  }
  return true
}

// Compare local pixels as well as the overall layout.
async function patch(data, x, y, width, height, scroll = false) {
  // Wheel targets are often blank space next to the text. Include several
  // neighbouring rows and the list edges.
  const dx = scroll ? Math.max(110, Math.round(width * 0.16)) : 72
  const dy = scroll ? Math.max(55, Math.round(height * 0.1)) : 32
  const left = Math.max(0, x - dx), top = Math.max(0, y - dy)
  const crop = await pixels(data).extract({ left, top, width: Math.min(dx * 2 + 1, width - left),
    height: Math.min(dy * 2 + 1, height - top) }).removeAlpha().raw().toBuffer()
  if (!crop.some((v, i) => Math.abs(v - crop[i % 3]) > 40)) return
  return hash(crop)
}

export async function pointUnchanged(before, after, x, y, scroll = false) {
  const { width, height } = await pixels(before).metadata()
  const latest = await pixels(after).metadata()
  if (width !== latest.width || height !== latest.height || !similar(await layout(before), await layout(after))) return false
  const local = await patch(before, x, y, width, height, scroll)
  return Boolean(local) && local === await patch(after, x, y, width, height, scroll)
}

// Accessibility events can precede painting by several frames. Compare small
// local samples, but keep the original JPEG for both the verdict and the log.
async function sample(image) {
  const source = sharp(image)
  const { width, height } = await source.metadata()
  const pixels = await source.resize(160, 96, { fit: 'fill' }).removeAlpha().raw().toBuffer()
  return { width, height, pixels }
}

function difference(a, b) {
  if (!a || a.width !== b.width || a.height !== b.height) return 1
  let changed = 0
  for (let i = 0; i < a.pixels.length; i += 3) {
    if (Math.abs(a.pixels[i] - b.pixels[i]) > 12 || Math.abs(a.pixels[i + 1] - b.pixels[i + 1]) > 12 ||
        Math.abs(a.pixels[i + 2] - b.pixels[i + 2]) > 12) changed++
  }
  return changed / (160 * 96)
}

export async function sameView(before, latest) {
  const reference = await sample(before)
  const resized = await sharp(Buffer.from(latest.split(',').at(-1), 'base64'))
    .resize(reference.width, reference.height, { fit: 'fill' }).jpeg({ quality: 78 }).toBuffer()
  return difference(reference, await sample(resized)) < 0.003
}

export function expectedChange(step, expected = '') {
  const dialog = /弹窗|窗口|对话框|弹出框/
  if (/保持|仍然|不应|不出现|未弹出|仍为/.test(expected) && !/关闭|消失/.test(expected)) return
  if (dialog.test(expected) && /关闭|消失|收起/.test(expected)) return 'close'
  if (/(?:点击|选择|打开)[“「"]?(?:新增|新建|编辑|复制)/.test(step) ||
      /弹出|打开|出现|显示/.test(expected) && dialog.test(expected) ||
      /打开|调出|唤起/.test(step) && dialog.test(step)) return 'open'
  if (/菜单|列表|下拉框|选项卡|页面/.test(expected) && /展开|收起|跳转|打开|切换|进入/.test(expected)) return 'navigation'
}

async function formReady({ device, signal }, change) {
  if (!device?.controls || change !== 'close') return true
  const rows = await device.controls(signal)
  return !rows.some(row => row.heading)
}

export async function settledEvidence(env, { before, change } = {}) {
  const { capture, signal } = env
  const initial = before && change ? await sample(before) : undefined
  const minimumChange = change === 'navigation' ? 0.003 : 0.035
  let image, previous, quiet = 0
  const ready = await waitForUi(signal, async () => {
    image = await capture()
    signal.throwIfAborted()
    const current = await sample(image)
    // Ignore a blinking caret or clock. A small menu appearing on the old
    // screen is insufficient evidence of a dialog transition.
    quiet = difference(previous, current) < 0.003 ? quiet + 1 : 0
    previous = current
    return quiet >= 2 && difference(initial, current) >= minimumChange && formReady(env, change)
  })
  return { image, stable: quiet >= 2, timedOut: !ready }
}

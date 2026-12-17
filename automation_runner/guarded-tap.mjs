import { setTimeout as sleep } from 'node:timers/promises'
import sharp from 'sharp'
import { inspect } from './assertions.mjs'
import { pointUnchanged } from './step-evidence.mjs'

export class UnsafeTap extends Error {}
export class StalePoint extends UnsafeTap {}
export class LocationMiss extends UnsafeTap {}

// Independently verify the proposed point on the current screen, then guard against UI changes.
export async function inspectPoint({ agent, device, check, signal, checkControl }, { name, action, locate, prompt, verify }, previous) {
  signal.throwIfAborted()
  await check()
  let center = previous
  if (!center) {
    try {
      center = (await agent.aiLocate(locate, { abortSignal: signal }))?.center
    } catch (error) {
      signal.throwIfAborted()
      // Midscene can either omit the center or throw on a missing element.
      // Do not retry a model/transport failure as a missing control.
      if (!/^Element not found\s*:/i.test(error.message)) throw error
      throw new LocationMiss('未定位到指定控件。', { cause: error })
    }
  }
  signal.throwIfAborted()
  if (!Array.isArray(center) || center.length !== 2 || !center.every(Number.isFinite)) throw new LocationMiss('未定位到指定控件。')
  const [x, y] = center.map(Math.round)
  await check()
  const before = await device.screenshotBase64()
  const source = sharp(Buffer.from(before.split(',').at(-1), 'base64'))
  const { width, height } = await source.metadata()
  if (x < 0 || y < 0 || x >= width || y >= height) throw new LocationMiss('目标坐标超出界面。')
  const ring = '<svg width="' + width + '" height="' + height + '" xmlns="http://www.w3.org/2000/svg">' +
    '<circle cx="' + x + '" cy="' + y + '" r="14" fill="none" stroke="red" stroke-width="2"/></svg>'
  const marked = await source.composite([{ input: Buffer.from(ring) }]).jpeg({ quality: 85 }).toBuffer()
  const gate = await inspect(agent, [{ image: marked, time: Date.now() }], prompt, signal)
  signal.throwIfAborted()
  if (gate?.exact !== true || gate.safe !== true || gate.inModule !== true || (verify && !verify(gate))) {
    throw new UnsafeTap('无法确认「' + name + '」可安全' + action + '，未点击。')
  }
  await check()
  let consumed = false
  const verifyLive = async (scroll, confirm) => {
    if (consumed) throw new UnsafeTap('控件定位已失效，请重新核对。')
    consumed = true
    await checkControl?.()
    await check()
    const latest = await device.screenshotBase64()
    if (!await pointUnchanged(before, latest, x, y, scroll)) {
      throw new StalePoint(scroll ? '列表区域已变化，未滚动。' : '控件位置或界面已变化，未点击。')
    }
    await confirm?.(latest)
    signal.throwIfAborted()
  }
  const run = async (type, args, dispatch, confirm) => {
    const scroll = type === 'Scroll'
    await verifyLive(scroll, confirm)
    const input = device.actionSpace().find(item => item.name === type)
    if (!input) throw new UnsafeTap('节点缺少窗口内' + (type === 'Tap' ? '点击' : '滚动') + '能力。')
    signal.throwIfAborted()
    dispatch?.()
    await input.call({ locate: { center: [x, y], description: name }, ...args })
    await sleep(400, undefined, { signal })
    await check()
    if (scroll) {
      signal.throwIfAborted()
      const unchanged = await pointUnchanged(before, await device.screenshotBase64(), x, y, true)
      // A second boundary probe may reuse this verification only when the
      // exact same region is still displayed. Taps are always single-use.
      if (unchanged) consumed = false
      return !unchanged
    }
  }
  return {
    gate, center: [x, y], frame: before,
    // For Midscene aiTap the driver already has a pending gesture. Verify it
    // without issuing a separate click through the device.
    verifyTap: confirm => verifyLive(false, confirm),
    tap: (dispatch, confirm) => run('Tap', {}, dispatch, confirm),
    scroll: direction => run('Scroll', { direction, scrollType: 'singleAction', distance: 100 }),
  }
}

export async function guardedTap(env, spec) {
  await (await inspectPoint(env, spec)).tap(spec.dispatch)
}

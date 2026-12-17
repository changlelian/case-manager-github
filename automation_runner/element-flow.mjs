import { createHash } from 'node:crypto'
import { waitForUi } from './ui-wait.mjs'
import sharp from 'sharp'
import { atPoint, caption, learnControl, observe, observedControl, replayControl } from './control-locator.mjs'
import { PageLibrary, applicationKey } from './page-library.mjs'

const hash = input => createHash('sha256').update(input).digest('hex')
const forbidden = /删除|清空|移除|保存|提交|确定|确认|应用更改|发布|退出|注销|登录|密码|口令|密钥|令牌|验证码|支付|购买|授权|允许|安装|导入|导出|下载|上传|发送|重置|覆盖|恢复|启用|禁用|开关|切换|运行|执行|启动|停止|重启|升级|连接|断开|传感器|机器人|激光|标定|焊接|必须执行|强制/i

// A replay describes a narrow, explicit UI instruction. No model-generated value,
// free-form script, or raw input from a previous case can become a command.
function instruction(text, data) {
  const input = text.match(/^(?:在|向)?[「“"]([^「」“”"]{1,48})[」”"](?:输入框|文本框)?(?:中|里)?(?:填写|填入|输入)[「“"]([^「」“”"\r\n]{1,512})[」”"]$/)
  if (input && !forbidden.test(input[1])) {
    let value = input[2]
    const variable = value.match(/^\$\{([\w\u4e00-\u9fa5]{1,40})\}$/)
    if (variable) {
      let values
      try { values = JSON.parse(data) } catch { return }
      if (!values || !Object.hasOwn(values, variable[1]) || forbidden.test(variable[1])) return
      value = values[variable[1]]
    }
    if (typeof value !== 'string' || !value || value.length > 512 || /[\x00-\x1f\x7f$]/.test(value)) return
    return { name: input[1], kind: 'input', value }
  }
  if (forbidden.test(text) || /[，,；;、]|然后|并且|之后|并|检查|验证|等待|如果|再次|两次/.test(text)) return
  const tap = text.match(/^(?:点击|单击|打开|展开|选择)(?:当前[\u4e00-\u9fa5]{0,16}侧的|右侧的?|左侧的?)?[“「"]?([\u4e00-\u9fa5]{2,40}?)[”」"]?(?:按钮|菜单|选项|标签页)?$/)
  if (!tap || !/(?:管理|菜单|列表|详情|首页|设置|帮助|查询|筛选|选项|标签页|分页|下一页|上一页|预览|^查看|^展开|^新增工件库$)/.test(tap[1])) return
  return { name: tap[1], kind: 'tap' }
}

function compile(step, data) {
  const text = step.trim().replace(/^(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*/, '').replace(/[。；;]$/, '')
  const parts = text.split(/[，；;,]\s*(?=点击|展开|打开|单击|选择|在[「“"])/)
  if (parts.length > 4) return []
  const actions = parts.map(part => instruction(part, data))
  if (!actions.every(Boolean)) return []
  return actions.map((action, index) => ({ ...action, text: parts[index] }))
}

// The worksheet uses one field per line, separated by an ideographic space.
// Re-read only literal values for the fields explicitly named by this step.
function formInputs(part, data) {
  const short = part.match(/^(?:先填|填入|填写)(库名|操作员|备注)和(库名|操作员|备注)$/)
  const fields = short ? short.slice(1).map(name => ({ 库名: '工件库名称', 备注: '备注信息' })[name] ?? name) :
    part === '按测试数据依次填写“工件库名称”“操作员”“备注信息”' ? ['工件库名称', '操作员', '备注信息'] : []
  if (!fields.length || new Set(fields).size !== fields.length) return
  const lines = String(data ?? '').split(/\r?\n/)
  const result = []
  for (const name of fields) {
    const matches = lines.filter(s => s.startsWith(name + '　') || s.startsWith(name + '：') || s.startsWith(name + '\t'))
    if (matches.length !== 1) return
    const value = matches[0].slice(name.length + 1)
    if (value !== value.trim() || /^(?:留空|为空|空白|不填|不输入|无|随机|重复)|空格|换行|制表符|个字符|[“”「」"$]/.test(value)) return
    const text = '在“' + name + '”输入“' + value + '”'
    const input = instruction(text, data)
    if (!input) return
    result.push({ ...input, text })
  }
  return result
}

// Keep quoted data intact. A natural instruction may have an unstructured
// suffix. Only a complete, deterministic prefix can be replayed in that case.
function actionPlan(step, data) {
  step = step.trim().replace(/^(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*/, '')
  const parts = []
  let quote, start = 0
  const pairs = { '「': '」', '“': '”', '"': '"' }
  for (let i = 0; i < step.length; i++) {
    const c = step[i]
    if (quote) { if (quote === c) quote = null; continue }
    if (pairs[c]) quote = pairs[c]
    else if ('，,；;。'.includes(c)) {
      if (step.slice(start, i).trim()) parts.push(step.slice(start, i).trim())
      start = i + 1
    }
  }
  if (step.slice(start).trim()) parts.push(step.slice(start).trim())
  const actions = []
  if (quote || parts.some(p => /^(如果|若|检查|核对|验证|等待|当|直到|否则|再次|重复)/.test(p))) return { actions }
  for (const [index, part] of parts.entries()) {
    const normalized = part.replace(/^点击右侧当前库名旁的“工件库管理”$/, '点击右侧“工件库管理”')
      .replace(/^单击菜单第一项“新增工件库”$/, '选择“新增工件库”')
    const parsed = formInputs(normalized, data) ?? compile(normalized, data)
    if (actions.length + parsed.length > 48 || !parsed.length) {
      const tail = parts.slice(index).join('，')
      if (forbidden.test(tail) || !/^(先填|填入|填写|输入|点击|选择|在|单击|按下|打开|展开)/.test(part)) return { actions: [] }
      return { actions, tail }
    }
    actions.push(...parsed)
  }
  return { actions }
}

const kinds = { Tap: 'tap', Input: 'input', ClearInput: 'clear', KeyboardPress: 'key',
  DoubleClick: 'double', RightClick: 'right', Hover: 'hover', Scroll: 'scroll', Swipe: 'swipe' }
const labels = { tap: '点击', input: '输入', clear: '清空输入', key: '按键', double: '双击',
  right: '右击', hover: '悬停', scroll: '滚动', swipe: '滑动', other: '其他操作' }

function agrees(task, action) {
  return task?.status === 'finished' && task.param?.locate?.center &&
    (action.kind === 'tap' ? task.subType === 'Tap' : task.subType === 'Input' &&
      task.param.value === action.value && (!task.param.mode || task.param.mode === 'replace'))
}

const pixels = data => sharp(Buffer.from(data.split(',').at(-1), 'base64'))
// 512-bit horizontal gradient hash. Only the hash leaves the node.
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

// Verify the exact local image as well as overall layout, not just a remembered point.
async function patch(data, x, y, width, height, scroll = false) {
  // Wheel targets are often blank space next to the text. Include several
  // neighbouring rows and the list edges, leaving tap/replay hashes unchanged.
  const dx = scroll ? Math.max(110, Math.round(width * 0.16)) : 72
  const dy = scroll ? Math.max(55, Math.round(height * 0.1)) : 32
  const left = Math.max(0, x - dx), top = Math.max(0, y - dy)
  const crop = await pixels(data).extract({ left, top, width: Math.min(dx * 2 + 1, width - left),
    height: Math.min(dy * 2 + 1, height - top) }).removeAlpha().raw().toBuffer()
  if (!crop.some((v, i) => Math.abs(v - crop[i % 3]) > 40)) return
  return hash(crop)
}

async function signature(action, task, nextImage, observation = false) {
  const { param, uiContext } = task
  const [x, y] = param.locate.center.map(Math.round)
  const image = uiContext.screenshot.base64
  const { width, height } = await pixels(image).metadata()
  if (width !== uiContext.shotSize.width || height !== uiContext.shotSize.height ||
      x < 0 || y < 0 || x >= width || y >= height || width < 32 || height < 32) return
  const local = await patch(image, x, y, width, height)
  if (!local) return
  const before = await layout(image), after = await layout(nextImage)
  if (!observation && action.kind === 'tap' && before === after) return
  return { width, height, u: Math.round(x * 1e6 / width), v: Math.round(y * 1e6 / height),
    layout: before, patch: local, after }
}

export async function pointUnchanged(before, after, x, y, scroll = false) {
  const { width, height } = await pixels(before).metadata()
  const latest = await pixels(after).metadata()
  if (width !== latest.width || height !== latest.height || !similar(await layout(before), await layout(after))) return false
  const local = await patch(before, x, y, width, height, scroll)
  return Boolean(local) && local === await patch(after, x, y, width, height, scroll)
}

async function match(device, locator) {
  if (!locator?.patch) return
  const image = await device.screenshotBase64()
  const { width, height } = await pixels(image).metadata()
  if (width !== locator.width || height !== locator.height) return
  const x = Math.round(locator.u * width / 1e6), y = Math.round(locator.v * height / 1e6)
  if (!Number.isInteger(x) || !Number.isInteger(y) || x < 0 || y < 0 || x >= width || y >= height) return
  if (!similar(await layout(image), locator.layout) ||
      await patch(image, x, y, width, height) !== locator.patch) return
  return [x, y]
}

export class ElementMismatch extends Error {}

async function replay(action, locator, center, device, agent, signal) {
  const handler = device.actionSpace().find(item => item.name === (action.kind === 'tap' ? 'Tap' : 'Input'))
  signal.throwIfAborted()
  // Use the same window-bound or package-guarded primitive as Midscene. Never
  // re-run the instruction on a timeout after dispatch, even if the UI is slow.
  const locate = { center, description: action.name }
  await handler.call(action.kind === 'tap' ? { locate } : { locate, value: action.value }, { signal, replay: action })
  let image
  const matched = await waitForUi(signal, async () => {
    image = await device.screenshotBase64()
    const seen = await layout(image)
    return similar(seen, locator.after) && (action.kind === 'input' || seen !== locator.layout)
  })
  if (!matched) throw new ElementMismatch('复用「' + action.name + '」后界面与历史状态不符，已停止以避免重复操作。')
  await agent.recordToReport('复用元素 · ' + action.name, { screenshotBase64: image })
}

export class ElementFlow {
  constructor(testCase, config) {
    const target = config.windowsLaunch?.path || config.target?.package || config.targetName
    const scope = [1, config.engine, target, config.target?.serial, testCase.module,
      testCase.skills.map(s => [s.id, s.number]), testCase.policy]
    this.scope = scope
    this.app = config.engine === 'midscene-desktop' ? applicationKey(config) : undefined
    this.module = testCase.module
    const steps = testCase.actions ?? testCase.steps.split(/\r?\n/).map(s => s.trim()).filter(Boolean)
    const keyed = actions => actions.map(action => {
      const instruction = action.kind === 'tap' ? action.text : action.text.split(/(?:填写|填入|输入)[「“"]/)[0]
      return { ...action, key: hash(JSON.stringify([...scope, action.kind, action.name, instruction])) }
    })
    this.steps = steps.map(step => keyed(compile(step, testCase.test_data)))
    this.plans = steps.map(step => {
      const { actions, tail } = actionPlan(step, testCase.test_data)
      const counts = new Map()
      const planned = keyed(actions).map(action => {
        const occurrence = (counts.get(action.key) ?? 0) + 1
        counts.set(action.key, occurrence)
        if (occurrence > 1) action.key = hash(action.key + '/' + occurrence)
        return action
      })
      return { actions: planned, tail }
    })
    this.keys = [...new Set(this.plans.flatMap(plan => plan.actions.map(a => a.key)))]
    this.results = []
    this.entries = new Map()
  }

  load(entries, reporting = 'step', mode, catalog) {
    this.entries = new Map(entries.map(entry => [entry.key, entry]))
    this.legacy = reporting !== 'step'
    this.byAction = !this.legacy && mode === 'actions'
    if (this.byAction && this.app && Array.isArray(catalog)) this.library = new PageLibrary(this.app, this.module, catalog)
  }

  // Drain the current step exactly once. The event sequence handles transport retries.
  stepFeedback(number, passed = true) {
    const pages = this.library?.drain(number, passed) ?? {}
    if (this.legacy || !this.results.length) return pages
    const results = this.results.splice(0)
    // A failed assertion can count a replay attempt, but must not teach a locator.
    const elements = passed ? results : results.filter(row => !['learn', 'observe'].includes(row.source)).map(row => {
      const { locator, ...attempt } = row
      return attempt
    })
    return elements.length ? { ...pages, element_step: number, elements } : pages
  }

  finalFeedback(passed) {
    // Older platforms only understand a batch on the final verdict.
    return this.legacy && passed && this.results.length ? { elements: this.results } : {}
  }

  result(action, source, locator) {
    const { key, name, kind } = action
    const entry = this.entries.get(key)
    if (entry?.enabled === false) return
    this.results.push({ key, name, kind, source, ...(entry && { id: entry.id }), ...(locator && { locator }) })
  }

  async collect({ original, cursor, remaining, tail, observed, traces, device, signal }) {
    // Unknown actions are inventory only. Never infer replayable code, typed
    // content or a button name from the model's free-form description.
    // Some planners focus an edit before Input. Keep that click in history,
    // but align only the value-bearing action with the declared input.
    const focus = new Set()
    for (let i = 0; i + 1 < observed.length; i++) {
      const t = traces[i], next = traces[i + 1]
      if (observed[i].subType === 'Tap' && observed[i + 1].subType === 'Input' && t?.target?.role === 'Edit' &&
          t.type === 'Tap' && next?.type === 'Input' && next.verified && observedControl(t) &&
          JSON.stringify(observedControl(t)) === JSON.stringify(observedControl(next))) focus.add(i)
    }
    const aligned = observed.filter((_, i) => !focus.has(i))
    const exact = !tail && remaining.length === aligned.length && remaining.every((a, i) => agrees(aligned[i], a))
    let actionIndex = 0
    let last, missed = false, prefix = true
    for (const [i, task] of observed.entries()) {
      if (task.status !== 'finished') { prefix = false; continue }
      signal.throwIfAborted()
      const position = cursor + i + 1
      const kind = kinds[task.subType] ?? 'other'
      const trace = traces[i]?.type === task.subType ? traces[i] : undefined
      const center = task.param?.locate?.center
      const target = trace && atPoint(trace.before, center)
      const verified = target && target === trace.target ? trace : undefined
      const page = trace && this.library?.scan(trace.before)
      const found = this.library?.find(page, verified?.target, task.param?.locate?.description)
      if (trace?.after && kind === 'tap') this.library?.scan(trace.after,
        target?.role !== 'Edit' ? caption(target) : undefined)
      if (focus.has(i)) {
        this.library?.record(found, kind, position)
        if (!found && verified) this.result({ key: hash(JSON.stringify([...this.scope, 'focus', original, position])),
          name: caption(target) ?? '输入框', kind }, 'observe', { observe: true, position, control: observedControl(verified) })
        continue
      }
      const a = remaining[actionIndex++]
      // Extra SDK actions may not silently shift learned positions. For a
      // partial plan require independent UIA confirmation of the named target.
      const known = caption(target)
      const nameHint = a?.name === '备注' && known === '备注信息' ? '备注' : known
      prefix = Boolean(prefix && a && agrees(task, a) && (!nameHint || nameHint === a.name) &&
        (exact || (tail && nameHint === a.name)))
      if (prefix && this.entries.get(a.key)?.enabled === false) continue
      const attributes = prefix && learnControl(a, verified, traces[i + 1])
      const control = observedControl(verified)
      if (found) {
        const independent = a && agrees(task, a) && nameHint === a.name && learnControl(a, verified, traces[i + 1])
        if (attributes && found.item.name.includes(' · ') && /^[一-鿿]{2,24}$/.test(a.name)) found.item.name = a.name
        this.library.record(found, kind, position, attributes || independent,
          found.entry?.locator?.control && a && agrees(task, a) ? 'miss' : undefined)
        continue
      }
      let visual
      if (center && task.uiContext?.screenshot?.base64 && (prefix || !control)) {
        try {
          const after = observed[i + 1]?.uiContext?.screenshot?.base64 ?? (last ??= await device.screenshotBase64())
          visual = await signature({ kind }, task, after, !prefix)
        } catch { signal.throwIfAborted() }
      }
      if (prefix && (attributes || visual)) {
        const entry = this.entries.get(a.key)
        this.result(a, entry ? 'miss' : 'learn', { ...visual, ...attributes, position })
        if (entry) missed = true
        continue
      }
      if (!i && this.entries.get(a?.key)?.enabled) {
        this.result(a, 'miss')
        missed = true
      }
      const name = nameHint ?? (prefix ? a.name : labels[kind])
      const key = hash(JSON.stringify([...this.scope, 'observed', original, position, kind]))
      this.result({ key, name, kind }, 'observe', { observe: true, position, ...visual, ...(control && { control }) })
    }
    return missed
  }

  async run(index, original, device, agent, signal, perform, nodes) {
    let { actions, tail } = this.byAction ? this.plans[index] : { actions: this.steps[index] }
    // Only replay a matching YAML sequence. Never skip an aiAct prefix or
    // repeat an already dispatched field when a later cache lookup misses.
    if (nodes && (tail || nodes.length !== actions.length || actions.some((action, i) =>
      action.kind === 'tap' ? nodes[i].aiTap !== action.name :
        nodes[i].aiInput !== action.name || nodes[i].value !== action.value))) {
      actions = []
      tail = original
    }
    this.controlHits = []
    if (!this.byAction && !actions?.length) return perform(original)
    let cursor = 0
    for (const action of actions) {
      const live = this.library && device.controls ? await device.controls(signal) : undefined
      const found = live && this.library.resolve(live, action)
      const legacy = this.entries.get(action.key)
      // When a page is known, only its own controls may authorize dispatch.
      const imageOnly = legacy?.locator?.patch && !legacy.locator.control &&
        !live?.some(row => caption(row) === action.name) &&
        !this.library?.names.has(action.name)
      const entry = found?.entry ?? (live?.length && !imageOnly ? undefined : legacy)
      if (!entry?.enabled || entry.locator?.observe) break
      let upgrade
      try {
        const hit = this.byAction ? await replayControl(action, entry.locator, device, signal, live,
          rows => this.library?.scan(rows, action.name)) : undefined
        if (hit === 'conflict') break
        if (hit === false) throw new ElementMismatch('复用「' + action.name + '」后控件状态未达到预期，已停止以避免重复操作。')
        if (hit) this.controlHits.push(action.name)
        else {
          const center = await match(device, entry.locator)
          if (!center) break
          const send = () => replay(action, entry.locator, center, device, agent, signal)
          if (this.byAction && !entry.locator.control && device.controls) {
            const { traces } = await observe(device, signal, send)
            const learned = learnControl(action, traces[0])
            if (learned) upgrade = { ...entry.locator, ...learned, position: cursor + 1 }
          } else await send()
        }
      } catch (error) {
        if (error instanceof ElementMismatch && !this.legacy) {
          // In a compound step only the action whose transition failed is suspect.
          this.results.length = 0
          if (found) this.library.record(found, action.kind, cursor + 1, null, 'invalid')
          else this.result(action, 'invalid')
        }
        throw error
      }
      if (found) this.library.record(found, action.kind, cursor + 1, null, 'reuse')
      else this.result(action, 'reuse', upgrade)
      cursor++
    }
    const method = this.controlHits.length ? (this.controlHits.length === cursor ? '控件属性' : '控件属性和图像') : '图像'
    const reused = cursor ? '复用元素 · ' + actions.slice(0, cursor).map(a => a.name).join('、') + '（' + method + '）' : ''
    if (cursor && cursor === actions.length && !tail) return reused
    const remaining = actions.slice(cursor)
    const start = agent.dump?.executions?.length ?? 0
    const prompt = cursor ? [...remaining.map(a => a.text), tail].filter(Boolean).join('，') : original
    const { result, traces } = this.byAction ? await observe(device, signal, () => perform(prompt, cursor)) :
      { result: await perform(prompt, cursor) }
    // Learn only if the SDK actually executed the exact declared sequence.
    // Ignore extra clicks, ambiguous data bindings, and non-replace inputs.
    const observed = (agent.dump?.executions ?? []).slice(start).flatMap(e => e.tasks)
      .filter(task => task.type === 'Action Space')
    if (this.byAction) {
      if (this.library && !traces.length && device.controls) this.library.scan(await device.controls(signal))
      const missed = await this.collect({ original, cursor, remaining, tail, observed, traces, device, signal })
      return [reused, missed && '元素未匹配，已由 AI 重新识别', result].filter(Boolean).join('。')
    }
    const exact = observed.length === remaining.length && observed.every((task, i) => agrees(task, remaining[i]))
    let learned = []
    if (exact && remaining.some(a => this.entries.get(a.key)?.enabled !== false)) {
      try {
        const last = await device.screenshotBase64()
        learned = await Promise.all(remaining.map((a, i) =>
          signature(a, observed[i], observed[i + 1]?.uiContext.screenshot.base64 ?? last)))
      } catch {
        // An unusable SDK screenshot must not turn an already executed step into a retry.
        signal.throwIfAborted()
      }
    }
    let missed = false
    remaining.forEach((a, i) => {
      if (this.entries.get(a.key)?.enabled && (i === 0 || learned[i])) {
        missed = true
        this.result(a, 'miss', learned[i])
      } else if (learned[i]) this.result(a, 'learn', learned[i])
    })
    return [reused, missed && '元素未匹配，已由 AI 重新识别', result].filter(Boolean).join('。')
  }
}

import { createHash } from 'node:crypto'
import { caption } from './control-locator.mjs'

const digest = text => createHash('sha256').update(text).digest('hex')
const key = parts => digest(JSON.stringify(parts))
const roleNames = { Button: '按钮', MenuItem: '菜单项', Edit: '输入框', ComboBox: '下拉框', ListItem: '列表项',
  CheckBox: '复选框', TabItem: '标签页', Hyperlink: '链接', Slider: '滑块', RadioButton: '单选框', TreeItem: '树节点' }

export const applicationKey = config => digest(String(config.windowsLaunch?.path || config.targetName).trim().toLowerCase())
export const objectKey = (page, row) => key([page, row.role, row.id || row.label, row.parent || ''])
const signature = row => objectKey('', row)
const isField = row => row.role === 'Edit'
const valid = row => row && (row.id || row.label)
const identify = rows => new Set(rows.filter(valid).map(signature))
const visible = (set, rows) => rows.some(r => valid(r) && set.has(signature(r)))
const selector = row => Object.fromEntries(['role', 'id', 'label', 'parent'].filter(k => row[k]).map(k => [k, row[k]]))

// Model descriptions can include user input. A field hint must be a static
// label corroborated by the provider, never an arbitrary model string.
function display(row, description) {
  const name = caption(row)
  if (name) return name
  const field = description?.match?.(/([一-鿿]{2,15})(?:输入框|文本框)/)?.[1]
  if (isField(row) && field && !/密码|密钥|验证码|口令|令牌/.test(field) &&
      [field, '请输入' + field].some(value => digest(value) === row.label)) return field
  return (roleNames[row.role] ?? '控件') + ' · ' + signature(row).slice(0, 6)
}

function destination(rows, via, current) {
  const names = new Set(rows.map(caption))
  const heading = rows.find(r => r.heading)?.heading
  if (heading && /^[一-鿿]{2,24}$/.test(heading)) return heading
  if (rows.some(isField) && names.has('工件库名称')) {
    if (via === '新增工件库') return '新建工件库'
    if (via === '编辑当前工件库') return '编辑工件库'
    if (via === '复制工件库') return via
    if (current?.form && current.parent) return current.name
    // Identical create/edit forms opened before this case are ambiguous.
    return '未确认的工件库窗口'
  }
  if (names.has('新增工件库') || names.has('编辑当前工件库')) return '工件库管理'
}

// A stack describes the current path. A page identity is independent of how
// it was reached. Underlying controls visible through overlays stay with the
// parent. Never retain handles, rectangles or generation numbers between scans.
export class PageLibrary {
  constructor(app, module, catalog = []) {
    this.app = app
    this.module = module
    this.entries = new Map(catalog.map(entry => [entry.key, entry]))
    this.names = new Set(catalog.map(entry => entry.name))
    this.known = new Map()
    for (const entry of catalog) {
      if (!entry.signature || !entry.page_name || entry.status !== 'verified') continue
      if (!this.known.has(entry.page)) this.known.set(entry.page, { name: entry.page_name, keys: new Set() })
      this.known.get(entry.page).keys.add(entry.signature)
    }
    this.stack = []
    this.changes = new Map()
  }

  recognize(ids) {
    // Ignore control order, coordinates, and button enabled states. Never
    // choose between two equally plausible windows on the basis of their order.
    const matches = []
    for (const [id, { name, keys }] of this.known) {
      if (name === '主界面' || keys.size < 2 || keys.size !== ids.size || ![...keys].every(k => ids.has(k))) continue
      matches.push({ id, name })
    }
    return matches.length === 1 ? matches[0] : undefined
  }

  page(name, parent, via, status, identity = name, knownKey) {
    const id = knownKey ?? key([this.app, this.module, identity])
    const previous = this.stack.findIndex(item => item.key === id)
    if (previous >= 0) {
      this.stack.length = previous + 1
      return this.stack.at(-1)
    }
    const item = { key: id, name, parent: parent?.key, via, status, owned: new Set(), visible: new Set() }
    this.stack.push(item)
    return item
  }

  note(page) {
    if (!this.changes.has(page.key)) {
      const { key, name, parent, via, status } = page
      this.changes.set(key, { key, name, parent, via, status, controls: new Map(), entries: [] })
    }
    const record = this.changes.get(page.key)
    if (page.parent && page.via && !record.entries.some(e => e.parent === page.parent && e.via === page.via)) {
      record.entries.push({ parent: page.parent, via: page.via })
    }
    return record
  }

  scan(rows, via) {
    if (!rows?.some(valid)) return
    const root = this.stack[0] ?? this.page('主界面', null, undefined, 'verified')
    this.note(root)
    let current = this.stack.at(-1)
    const ids = identify(rows)
    const added = rows.filter(r => valid(r) && !current.visible.has(signature(r)))
    const explicit = destination(rows, via, current)
    const recovered = !explicit && (!current.visible.size || added.length && via) ? this.recognize(ids) : undefined
    const target = explicit || recovered?.name
    const returning = this.stack.findLastIndex(p => p.visible.size && p.visible.size === ids.size &&
      [...p.visible].every(id => ids.has(id)))
    if (target && target !== current.name) {
      const uncertain = target.startsWith('未确认')
      const parent = current.form && current.parent ? this.stack.at(-2) : current
      if (parent !== current) this.stack.pop()
      current = this.page(target, parent, via || (recovered ? undefined : target),
        uncertain ? 'conflict' : 'verified', target, recovered?.id)
    } else if (!target && returning >= 0) {
      this.stack.length = returning + 1
      current = this.stack.at(-1)
    } else if (!target && current !== root && !visible(current.owned, rows) &&
        ((!via && visible(root.owned, rows)) || /^(取消|确定|关闭|返回)$/.test(via))) {
      while (this.stack.length > 1 && !visible(this.stack.at(-1).owned, rows)) this.stack.pop()
      current = this.stack.at(-1)
    } else if (!target && via && added.length && current.visible.size &&
        !/^(取消|确定|返回|关闭|保存|提交|删除)$/.test(via)) {
      // New screens without a title need a stable entry and a second proof.
      const name = via === '当前工件库下拉框' ? '工件库列表' : via
      current = this.page(name, current, via, 'pending', ['entry', current.key, name])
    }
    current.visible = ids
    current.form = rows.some(isField)
    const inherited = new Set(this.stack.slice(0, -1).flatMap(p => [...p.owned]))
    const page = this.note(current)
    const seen = new Set()
    for (const row of rows) {
      if (!valid(row) || inherited.has(signature(row))) continue
      if (['ListItem', 'TreeItem'].includes(row.role) && !row.id) continue
      const id = objectKey(page.key, row)
      current.owned.add(signature(row))
      if (!page.controls.has(id)) {
        const previous = this.entries.get(id)
        page.controls.set(id, { name: display(row), control: selector(row), operations: [],
          ...(previous && { id: previous.id }) })
      }
      const item = page.controls.get(id)
      if (seen.has(id) || (item.control.label && item.control.label !== row.label)) item.conflict = true
      seen.add(id)
    }
    return page
  }

  find(page, row, description) {
    if (!page || !valid(row)) return
    const id = objectKey(page.key, row)
    const item = page.controls.get(id)
    if (!item) return
    if (description && item.name.includes(' · ')) item.name = display(row, description)
    const entry = this.entries.get(id)
    if (entry) item.id = entry.id
    return { item, entry, id }
  }

  resolve(rows, action) {
    const page = this.scan(rows)
    if (!page || page.status === 'conflict') return
    const matches = rows.map(row => this.find(page, row)).filter(found => found &&
      (found.item.name === action.name || (action.name === '备注' && found.item.name === '备注信息') ||
       found.entry?.name === action.name))
    if (matches.length !== 1 || matches[0].item.conflict) return
    const found = matches[0]
    if (!found.entry?.enabled || found.entry.kind !== action.kind || !found.entry.locator?.control) return
    return found
  }

  record(found, kind, position, proof, outcome) {
    if (!found || found.entry?.enabled === false) return
    const item = found.item
    if (!item.operations.includes(kind)) item.operations.push(kind)
    if (!item.position || proof) item.position = position
    if (proof && !item.conflict) item.proof = { kind, ...(proof.state && { state: proof.state }) }
    if (outcome) item.outcome = outcome
  }

  drain(number, passed) {
    const nodes = []
    for (const page of this.changes.values()) {
      const controls = [...page.controls.values()].filter(c => passed || c.outcome === 'invalid')
      if (!passed && !controls.length) continue
      const { parent, via, ...node } = page
      nodes.push({ ...node, controls })
    }
    this.changes.clear()
    return nodes.length ? { page_map: { app: this.app, nodes }, ...(number && { element_step: number }) } : {}
  }
}

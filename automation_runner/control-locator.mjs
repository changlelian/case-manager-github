import { createHash } from 'node:crypto'

const digest = text => createHash('sha256').update(text).digest('hex')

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

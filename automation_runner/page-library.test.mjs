import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { ElementFlow } from './element-flow.mjs'
import { objectKey, PageLibrary } from './page-library.mjs'
import { WindowDevice } from './window-device.mjs'

const digest = s => createHash('sha256').update(s).digest('hex')
const row = (name, index, role = 'Button', extra = {}) => ({
  label: digest(name), role, index, generation: 1, x: 8 + index * 100, y: 20, w: 82, h: 40, enabled: true, ...extra,
})
const menu = row('工件库管理 v', 0), add = row('新增工件库', 1), edit = row('编辑当前工件库', 2)
const library = row('请输入工件库名称', 3, 'Edit'), operator = row('请输入操作员', 4, 'Edit')
const notes = row('可填写适用工位、焊缝类型或班组说明', 5, 'Edit')
const cancel = row('取消', 6), ok = row('确定', 7, 'Button', { enabled: false })
const form = [library, operator, notes, cancel, ok]
const start = '1、点击右侧“工件库管理”，选择“新增工件库”，填入库名和操作员。'
const config = { engine: 'midscene-desktop', targetName: 'Fixture' }
const signal = new AbortController().signal
const mock = () => ({ dump: { executions: [] } })
function flow(rows = [], user = '王工', step = start) {
  const f = new ElementFlow({ actions: [step], skills: [], module: '新建工件库', test_data: '工件库名称　夹具10\n操作员　' + user }, config)
  f.load([], 'step', 'actions', rows)
  return f
}
function fixture() {
  const bridge = {
    calls: [], rows: [menu], value: '',
    async request(req) {
      this.calls.push(req.op)
      if (req.op === 'controls') return this.rows
      if (req.op === 'controlValue') return req.text === this.value
      if (req.op === 'controlInput' || req.op === 'text') this.value = req.text
      if (req.op === 'tap' || req.op === 'controlTap') {
        const i = req.index ?? Math.floor(req.x / 100)
        if (i === 0) this.rows = [menu, add, edit]
        if (i === 1 || i === 2) this.rows = [menu, ...form]
      }
      if (req.op === 'capture') assert.fail('unnecessary screenshot')
      return true
    },
  }
  const device = new WindowDevice(config, bridge)
  device.dimensions = { width: 900, height: 300 }
  return { bridge, device }
}
async function teach(step = start, pass = true) {
  const f = flow([], '王工', step), { device } = fixture(), agent = mock()
  const actions = Object.fromEntries(device.actionSpace().map(a => [a.name, a.call]))
  const tasks = []
  const run = async (r, value) => {
    const subType = value ? 'Input' : 'Tap'
    const param = { locate: { center: [r.x + 40, r.y + 20] }, value }
    await actions[subType](param)
    tasks.push({ type: 'Action Space', subType, status: 'finished', param })
  }
  await f.run(0, step, device, agent, signal, async () => {
    await run(menu)
    await run(add)
    await run(library)
    await run(library, '夹具10')
    await run(operator)
    await run(operator, '王工')
    agent.dump.executions.push({ tasks })
  })
  return f.stepFeedback(1, pass)
}

test('task 35 focus clicks do not prevent learning, scans unused buttons and replays on the correct page', async () => {
  const event = await teach()
  const nodes = event.page_map.nodes
  assert.deepEqual(nodes.map(p => p.name), ['主界面', '工件库管理', '新建工件库'])
  assert.equal(nodes[2].entries[0].parent, nodes[1].key)
  assert.equal(nodes[2].entries[0].via, '新增工件库')
  assert.deepEqual(nodes[2].controls.map(r => r.name), ['工件库名称', '操作员', '备注信息', '取消', '确定'])
  assert.deepEqual(nodes[2].controls[1].operations, ['tap', 'input'])
  assert.deepEqual(nodes[2].controls[4].operations, [])
  assert.equal(nodes[2].controls[4].proof, undefined)
  assert.doesNotMatch(JSON.stringify(event), /王工|夹具10|generation|center|width/)
  const entries = nodes.flatMap(p => p.controls.filter(c => c.proof).map(c => ({
    key: objectKey(p.key, c.control), name: c.name, id: 1, enabled: true, kind: c.proof.kind,
    locator: { control: c.control, state: c.proof.state },
  })))
  assert.equal(entries.length, 4)
  const variant = start.replace('点击右侧', '单击').replace('选择', '点击')
  const again = flow(entries, '赵工', variant), { bridge, device } = fixture()
  await again.run(0, variant, device, mock(), signal, assert.fail)
  assert.equal(bridge.value, '赵工')
  assert.equal(bridge.calls.filter(op => op === 'controlTap').length, 2)
  assert.equal(again.stepFeedback(1).page_map.nodes.flatMap(n => n.controls).filter(c => c.outcome === 'reuse').length, 4)
  assert.deepEqual(await teach(start, false), {})
})

test('a field shared by new and edit is isolated, including direct entry with no title', () => {
  const lib = new PageLibrary(digest('app'), 'library')
  const root = lib.scan([menu])
  lib.scan([menu, add, edit], '工件库管理')
  const create = lib.scan(form, '新增工件库')
  assert.equal(lib.scan([menu], '取消').key, root.key)
  lib.scan([menu, add, edit], '工件库管理')
  const modify = lib.scan(form, '编辑当前工件库')
  assert.equal(modify.name, '编辑工件库')
  assert.notEqual(objectKey(create.key, operator), objectKey(modify.key, operator))
  assert.equal(new PageLibrary(digest('app'), 'library').scan(form).status, 'conflict')
})

test('an unknown dialog title can be reached through two entries and has one identity', () => {
  const lib = new PageLibrary(digest('app'), 'library')
  lib.scan([menu])
  const modal = [row('说明', 0, 'Edit', { heading: '复制工件库' }), cancel]
  const first = lib.scan(modal, '复制工件库')
  lib.scan([menu], '取消')
  lib.scan([menu, add, edit], '工件库管理')
  const other = lib.scan(modal, '从模板复制')
  assert.equal(first.key, other.key)
  assert.equal(lib.drain(1, true).page_map.nodes.find(n => n.key === first.key).entries.length, 2)
})

test('duplicate provider labels cannot be replayed, dynamic list contents are not emitted', () => {
  const lib = new PageLibrary(digest('app'), 'library')
  lib.scan([menu, { ...menu }, row('客户现场编号', 1, 'ListItem')])
  const page = lib.drain(null, true).page_map.nodes[0]
  assert.equal(page.controls.length, 1)
  assert.equal(page.controls[0].conflict, true)
  assert.deepEqual(page.controls[0].operations, [])
  assert.doesNotMatch(JSON.stringify(page), /客户现场编号/)
})

test('recognizes a previously verified untitled panel from its controls, independently of order and enabled state', () => {
  const left = row('筛选条件', 0, 'Edit'), right = row('查询', 1)
  const page = digest('panel')
  const catalog = [left, right].map(r => ({ page, status: 'verified', page_name: '筛选面板',
    key: objectKey(page, r), signature: objectKey('', r) }))
  const lib = new PageLibrary(digest('app'), '测试', catalog)
  const recovered = lib.scan([{ ...right, enabled: false }, left])
  assert.equal(recovered.name, '筛选面板')
  assert.equal(recovered.key, page)
  const other = catalog.map(e => ({ ...e, page: digest('second') }))
  assert.equal(new PageLibrary(digest('app'), '测试', [...catalog, ...other]).recognize(
    new Set(catalog.map(c => c.signature))), undefined)
})

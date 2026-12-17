import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import sharp from 'sharp'
import { dropdownState, pickerArrow } from './dropdown-state.mjs'
import { libraryPopup, verifyListPage, IncompleteList } from './list-evidence.mjs'

test('library popup counts text rows independently of a missing first item', async () => {
  const row = { role: 'Button', label: createHash('sha256').update('当前工件库下拉框').digest('hex'),
    x: 10, y: 10, w: 466, h: 74 }
  const frame = await sharp(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="500" height="310">' +
    '<rect width="500" height="310" fill="#091e30"/><path d="M10 92 H476 M10 264 H476" stroke="gray" stroke-width="2"/>' +
    [120, 168, 216].map(y => '<rect x="38" y="' + y + '" width="68" height="17" fill="white"/>').join('') +
    '</svg>')).jpeg().toBuffer()
  assert.equal((await libraryPopup(frame, row)).count, 3)
  assert.equal(await libraryPopup(frame, { ...row, role: 'ComboBox' }), undefined)
  const page = { frame: frame.toString('base64'), gate: { current: '夹具03', items: ['基准库A', '夹具03'] } }
  await assert.rejects(verifyListPage({}, page, row), error => error instanceof IncompleteList && /3 行/.test(error.message))
})

test('task 45: a bright card behind the popup must not be counted or trigger redundant model calls', async () => {
  const hash = name => createHash('sha256').update(name).digest('hex')
  const row = { role: 'Button', label: hash('当前工件库下拉框'), currentDigest: hash('基准库A'),
    x: 10, y: 10, w: 466, h: 74 }
  const frame = await sharp(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="500" height="370">' +
    '<rect width="500" height="370" fill="#141414"/><rect y="265" width="500" height="90" fill="#292929"/>' +
    '<path d="M10 92 H476 M10 264 H476" stroke="#343434" stroke-width="2"/>' +
    '<path d="M10 328 H476" stroke="gray" stroke-width="2"/>' +
    [120, 168, 216, 285].map(y => '<rect x="38" y="' + y + '" width="68" height="17" fill="white"/>').join('') +
    '</svg>')).jpeg({ quality: 96 }).toBuffer()
  const popup = await libraryPopup(frame, row)
  assert.equal(popup.count, 3)
  assert.ok(popup.bottom < 270)
  const items = ['系统预留', '基准库A', '夹具03']
  const page = { frame: frame.toString('base64'), center: [120, 180],
    gate: { clear: true, current: '基准库A', items, singlePage: true, top: true, bottom: true } }
  assert.match(await verifyListPage({}, page, row), /控件当前值/)
  const reply = { clear: true, current: '基准库A', count: 3, items }
  const env = { signal: new AbortController().signal, agent: { createInsight: () => ({ aiQuery: async () => reply }) } }
  page.gate.items = items.slice(1)
  assert.match(await verifyListPage(env, page, row), /补全/)
  assert.deepEqual(page.gate.items, items)
  page.gate.items = items.slice(1)
  reply.clear = false
  await assert.rejects(verifyListPage(env, page, row), IncompleteList)
  reply.clear = true
  reply.items = [...items].reverse()
  await assert.rejects(verifyListPage(env, page, row), IncompleteList)
})

test('a verified UIA state takes priority over a guessed boolean, never over contradictory live evidence', () => {
  const gate = { expanded: false }
  assert.equal(dropdownState({ native: true, gate }).state, 'expanded')
  assert.equal(dropdownState({ native: false, gate: { expanded: null } }).state, 'collapsed')
  assert.equal(dropdownState({ native: false, gate: { optionsVisible: true } }).state, 'unknown')
  assert.equal(dropdownState({ arrow: 'up', gate: { optionsVisible: false } }).state, 'unknown')
  assert.equal(dropdownState({ native: false, sameList: true, gate }).state, 'unknown')
  assert.equal(dropdownState({ native: true, gate: { arrow: 'down', optionsVisible: false } }).state, 'unknown')
})

test('the absence of evidence is distinct from a confirmed closed picker', () => {
  for (const gate of [{}, { expanded: null }, { expanded: false }, { expanded: true },
    { arrow: 'up', optionsVisible: false }, { arrow: 'down', optionsVisible: true }]) {
    assert.equal(dropdownState({ native: null, gate }).state, 'unknown')
  }
  const gate = { expanded: false }
  assert.equal(dropdownState({ gate: { ...gate, arrow: 'up', optionsVisible: true } }).state, 'expanded')
  assert.equal(dropdownState({ gate: { ...gate, arrow: 'down', optionsVisible: false } }).state, 'collapsed')
  assert.equal(dropdownState({ gate, sameList: true }).state, 'expanded')
  assert.equal(dropdownState({ gate, sameList: true, arrow: 'down' }).state, 'unknown')
})

test('custom picker arrow follows the live control bounds and ignores adjacent menus and non-arrows', async () => {
  const hint = '当前工件库下拉框'
  const label = createHash('sha256').update(hint).digest('hex')
  for (const scale of [1, 2]) {
    const row = { role: 'Button', hint, label, x: 20 * scale, y: 10 * scale, w: 466 * scale, h: 74 * scale }
    for (const [path, expected] of [['M452 50 L458 44 L464 50', 'up'], ['M452 44 L458 50 L464 44', 'down'],
      ['M452 47 L464 47', undefined], ['M452 47 L464 40', undefined], ['', undefined]]) {
      const frame = await sharp(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="' + 640 * scale +
        '" height="' + 100 * scale + '" viewBox="0 0 640 100"><rect width="640" height="100" fill="#091e30"/>' +
        '<path d="M570 44 L576 50 L582 44 ' + path + '" fill="none" stroke="#a0bbcc" stroke-width="3"/></svg>'))
        .jpeg().toBuffer()
      assert.equal(await pickerArrow(frame.toString('base64'), row), expected)
    }
  }
})

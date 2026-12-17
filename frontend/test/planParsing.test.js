import test from 'node:test'
import assert from 'node:assert/strict'
import { parseScopes, parseRows } from '../src/views/automation/planParsing.js'

const rows = [
  { id: 10617, state: 'ready', method: 'manual' },
  { id: 10618, state: 'ready', method: 'ai' },
  { id: 10653, state: 'pending' },
]

test('current, filtered, unfinished and all use the plan, not the visible page', () => {
  const scopes = parseScopes(rows, rows[1], rows.slice(1))
  const ids = key => scopes.find(s => s.key === key).rows.map(r => r.id)
  assert.deepEqual(ids('current'), [10618])
  assert.deepEqual(ids('filtered'), [10618, 10653])
  assert.deepEqual(ids('pending'), [10653])
  assert.deepEqual(ids('all'), [10617, 10618, 10653])
  assert.deepEqual(parseScopes(rows.slice(0, 2), rows[0], rows.slice(0, 2)).map(s => s.key), ['current', 'all'])
})

test('AI saves one case at a time with updated revisions, original uses one transaction', async () => {
  for (const method of ['ai', 'original']) {
    const calls = []
    await parseRows(rows, method, 7, async data => {
      calls.push(data)
      return { revision: data.revision + 1 }
    })
    assert.deepEqual(calls.map(c => c.cases), method === 'ai' ? [[10617], [10618], [10653]] : [[10617, 10618, 10653]])
    assert.deepEqual(calls.map(c => c.revision), method === 'ai' ? [7, 8, 9] : [7])
    assert.deepEqual(calls.map(c => c.replace_existing), method === 'ai' ? [true, true, false] : [true])
    assert.ok(calls.every(c => c.method === method))
  }
})

test('stop after current AI request leaves later cases untouched', async () => {
  const calls = []
  await parseRows(rows, 'ai', 7, async data => {
    calls.push(data)
    return { revision: 8 }
  }, () => calls.length > 0)
  assert.equal(calls.length, 1)
})

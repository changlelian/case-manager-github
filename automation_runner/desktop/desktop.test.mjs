import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createHash } from 'node:crypto'
import { readEnrollment, bind, detectDevices, validateNode, platformRequest, chooseDevice } from './connection.mjs'

const ticket = 'init_' + 'a'.repeat(43)
const token = 'desk_' + 'b'.repeat(43)
const launch = { path: 'D:\\Demo.exe', arguments: [] }
const info = { id: 12, origin: 'https://host.example:5173', ticket, platform: 'windows',
  targetHash: createHash('sha256').update(JSON.stringify([launch.path])).digest('hex') }

test('read only the embedded enrollment record and reuse a protected session', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'node-test-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const path = join(dir, 'test.exe')
  const payload = Buffer.from(JSON.stringify(info))
  const tail = Buffer.from('0000CMNODE01')
  tail.writeUInt32LE(payload.length)
  await writeFile(path, Buffer.concat([Buffer.alloc(40), payload, tail]))
  assert.deepEqual(await readEnrollment(path), info)
  let calls = 0
  const store = { save: async value => writeFile(path, Buffer.from(value).toString('base64')),
    load: async () => calls ? Buffer.from(await readFile(path, 'utf8'), 'base64').toString() : null }
  const redeem = async code => { calls++; assert.equal(code, ticket); return token }
  assert.equal(await bind(info, store, redeem), token)
  assert.equal(await bind(info, store, redeem), token)
  assert.equal(calls, 1)
  await assert.rejects(readEnrollment(path))
  await assert.rejects(bind(info, { load: async () => null }, async () => 'invalid'))
})

test('only the downloaded application and node can be used', () => {
  const node = { id: 12, platform: 'windows', windows_launch: launch }
  validateNode(info, node)
  assert.throws(() => validateNode(info, { ...node, id: 25 }))
  assert.throws(() => validateNode(info, { ...node, windows_launch: { ...launch, arguments: ['--changed'] } }))
  assert.throws(() => validateNode(info, { ...node, platform: 'android' }))
})

test('ADB auto-pairs one authorized device, never silently replaces an assigned device', () => {
  const devices = detectDevices('List of devices attached\nabc device product:abc model:Demo_X\nxyz unauthorized\n')
  assert.equal(devices[0].label, 'Demo X')
  assert.equal(chooseDevice(devices, null), 'abc')
  assert.throws(() => chooseDevice(devices, 'xyz'), /授权/)
  assert.throws(() => chooseDevice(devices, 'not-seen'), /未找到/)
  assert.throws(() => chooseDevice([], null), /USB/)
  const many = [...devices, { serial: 'def', state: 'device' }]
  assert.throws(() => chooseDevice(many, null), /选择/)
  assert.equal(chooseDevice(many, 'abc'), 'abc')
})

test('enrollment rejects redirects and reports expiration without leaking the key', async () => {
  const fake = async (url, options) => {
    assert.equal(options.redirect, 'error')
    assert.equal(options.headers.Authorization, 'Bearer '+ticket)
    return new Response(ticket, { status: 401 })
  }
  await assert.rejects(platformRequest(info.origin, ticket, 'connect/', {}, fake),
    e => e.status === 401 && !e.message.includes(ticket))
})

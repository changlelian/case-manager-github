import test from 'node:test'
import assert from 'node:assert/strict'
import { formatTestDevices } from '../src/composables/formatTestCaseText.js'

test('device display uses one line per name and preserves punctuation and selection order', () => {
  assert.equal(formatTestDevices({
    test_device_names: ['测试台、备用', '设备 B'],
    test_device_name: '测试台、备用、设备 B',
  }), '测试台、备用\n设备 B')
  assert.equal(formatTestDevices({ test_device_names: ['A'] }), 'A')
  assert.equal(formatTestDevices({ test_device_names: [] }), '—')
})

test('device display also handles older responses', () => {
  assert.equal(formatTestDevices({ test_device_name: 'A、B' }), 'A\nB')
  assert.equal(formatTestDevices({}), '—')
})

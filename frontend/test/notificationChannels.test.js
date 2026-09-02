import assert from 'node:assert/strict'
import test from 'node:test'

import {
  getNotificationChannel,
  getNotificationChannelState,
} from '../src/composables/notificationChannels.js'

test('provides a Feishu webhook channel with its own setting key', () => {
  const channel = getNotificationChannel('feishu')

  assert.equal(channel.label, '飞书')
  assert.equal(channel.settingKey, 'feishu_webhook')
  assert.match(channel.example, /open\.feishu\.cn/)
})

test('keeps the existing WeCom webhook channel available', () => {
  const channel = getNotificationChannel('wecom')

  assert.equal(channel.settingKey, 'wecom_webhook')
})

test('reports an unconfigured channel until its webhook contains a value', () => {
  assert.deepEqual(getNotificationChannelState('   '), {
    label: '未配置',
    type: 'info',
  })
  assert.deepEqual(getNotificationChannelState('https://open.feishu.cn/open-apis/bot/v2/hook/token'), {
    label: '已配置',
    type: 'success',
  })
})

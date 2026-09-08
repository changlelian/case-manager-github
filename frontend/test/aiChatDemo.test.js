import assert from 'node:assert/strict'
import test from 'node:test'

import { DEMO_AI_REPLY, useAiChatDemo } from '../src/composables/useAiChatDemo.js'

test('opens and closes the chat panel without clearing messages', () => {
  const chat = useAiChatDemo()
  chat.messages.value.push({ role: 'user', content: '保留这条消息' })

  chat.openChat()
  assert.equal(chat.isOpen.value, true)
  chat.closeChat()

  assert.equal(chat.isOpen.value, false)
  assert.deepEqual(chat.messages.value, [{ role: 'user', content: '保留这条消息' }])
})

test('does not send a blank draft', () => {
  const chat = useAiChatDemo()
  chat.draft.value = '   '

  assert.equal(chat.sendMessage(), false)
  assert.deepEqual(chat.messages.value, [])
  assert.equal(chat.isReplying.value, false)
})

test('adds a user message and a delayed local demonstration reply', () => {
  let scheduledReply
  let scheduledCount = 0
  const chat = useAiChatDemo({
    schedule: callback => {
      scheduledCount += 1
      scheduledReply = callback
    },
  })
  chat.draft.value = '如何补全测试用例？'

  assert.equal(chat.sendMessage(), true)
  assert.equal(chat.draft.value, '')
  assert.equal(chat.isReplying.value, true)
  assert.deepEqual(chat.messages.value, [{ role: 'user', content: '如何补全测试用例？' }])
  assert.equal(scheduledCount, 1)

  chat.draft.value = '第二条消息'

  assert.equal(chat.sendMessage(), false)
  assert.equal(chat.draft.value, '第二条消息')
  assert.deepEqual(chat.messages.value, [{ role: 'user', content: '如何补全测试用例？' }])
  assert.equal(scheduledCount, 1)

  scheduledReply()

  assert.equal(chat.isReplying.value, false)
  assert.deepEqual(chat.messages.value, [
    { role: 'user', content: '如何补全测试用例？' },
    { role: 'assistant', content: DEMO_AI_REPLY },
  ])
})

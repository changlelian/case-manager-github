import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const widgetPath = fileURLToPath(new URL('../src/components/AiChatWidget.vue', import.meta.url))
const layoutPath = fileURLToPath(new URL('../src/components/Layout.vue', import.meta.url))

test('renders an accessible launcher and a closable AI chat panel', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /aria-label="打开 AI 问答"/)
  assert.match(source, /aria-label="关闭 AI 问答"/)
  assert.match(source, /v-if="isOpen"/)
  assert.match(source, /@keydown\.enter\.prevent="handleSend"/)
  assert.match(source, /AI 正在思考…/)
  assert.match(source, /@click="closeChat"/)
})

test('mounts the shared AI chat widget in the protected layout', () => {
  const source = readFileSync(layoutPath, 'utf8')

  assert.match(source, /import AiChatWidget from '\.\/AiChatWidget\.vue'/)
  assert.match(source, /<AiChatWidget\s*\/>/)
})

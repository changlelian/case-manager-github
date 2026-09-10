import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const widgetPath = fileURLToPath(new URL('../src/components/AiChatWidget.vue', import.meta.url))
const layoutPath = fileURLToPath(new URL('../src/components/Layout.vue', import.meta.url))

test('renders an accessible, always-on-top global AI assistant launcher and panel', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /v-if="!isOpen"/)
  assert.match(source, /aria-label="打开 AI 智能体"/)
  assert.match(source, /z-index:\s*3000/)
  assert.match(source, /v-if="isOpen"/)
  assert.match(source, /class="chat-header-title"/)
  assert.match(source, /aria-hidden="true"><ChatDotRound \/><\/el-icon>/)
  assert.match(source, />小奥AI助手</)
  assert.match(source, /aria-label="最小化 AI 智能体"/)
  assert.match(source, /aria-label="关闭 AI 智能体"/)
  assert.match(source, /z-index:\s*3001/)
  assert.match(source, /@click="minimizeAndRestoreFocus"/)
  assert.match(source, /@click="closeAndRestoreFocus"/)
  assert.match(source, /window\.addEventListener\('keydown', handleKeydown\)/)
  assert.match(source, /window\.removeEventListener\('keydown', handleKeydown\)/)
  assert.match(source, /event\.isComposing/)
  assert.match(source, /event\.key !== 'Enter'/)
  assert.match(source, /event\.key === 'Escape'/)
  assert.match(source, /chat-panel-enter-active/)
  assert.match(source, /@media \(max-width: 480px\)/)
})

test('gives the assistant a taller, compact reading layout without reducing body text size', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /height:\s*min\(720px, calc\(100vh - 48px\)\)/)
  assert.match(source, /height:\s*min\(720px, calc\(100vh - 24px\)\)/)
  const messageStyles = source.match(/\.chat-message\s*\{[\s\S]*?\n\}/)?.[0] || ''
  const markdownBlockStyles = source.match(/\.chat-message-content :deep\(h1\),[\s\S]*?\n\}/)?.[0] || ''

  assert.match(messageStyles, /padding:\s*8px 10px/)
  assert.match(messageStyles, /font-size:\s*14px/)
  assert.match(messageStyles, /line-height:\s*1\.5/)
  assert.match(markdownBlockStyles, /margin:\s*0 0 4px/)
})

test('widens the desktop widget and restores chat scroll position after minimizing', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /width:\s*min\(440px, calc\(100vw - 48px\)\)/)
  assert.match(source, /@media \(max-width: 480px\)[\s\S]*?width:\s*calc\(100vw - 24px\)/)
  assert.match(source, /const savedMessagesScrollTop = ref\(null\)/)
  assert.match(source, /const saveMessagesScrollPosition = \(\) => \{[\s\S]*?savedMessagesScrollTop\.value = element \? element\.scrollTop : null/)
  assert.match(source, /const restoreMessagesScrollPosition = async \(\) => \{[\s\S]*?element\.scrollTop = savedMessagesScrollTop\.value/)
  assert.match(source, /const openChat = async \(\) => \{[\s\S]*?await restoreMessagesScrollPosition\(\)/)
  assert.match(source, /const minimizeAndRestoreFocus = async \(\) => \{[\s\S]*?saveMessagesScrollPosition\(\)[\s\S]*?minimizeChat\(\)/)
  assert.match(source, /const closeAndRestoreFocus = async \(\) => \{[\s\S]*?savedMessagesScrollTop\.value = null[\s\S]*?closeChat\(\)/)
})

test('keeps assistant markdown lists compact without changing user-entered line breaks', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const assistantContentStyles = source.match(/\.chat-message--assistant \.chat-message-content\s*\{[\s\S]*?\n\}/)?.[0] || ''
  const userContentStyles = source.match(/\.chat-message-content\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(assistantContentStyles, /white-space:\s*normal/)
  assert.match(userContentStyles, /white-space:\s*pre-wrap/)
  assert.match(source, /\.chat-message-content :deep\(p\),[\s\S]*?margin:\s*0 0 3px/)
  assert.match(source, /\.chat-message-content :deep\(li\)\s*\{[\s\S]*?margin:\s*0/)
  assert.match(source, /\.chat-message-content :deep\(li \+ li\)\s*\{[\s\S]*?margin-top:\s*2px/)
})

test('uses only the global assistant contract and presents query sources safely', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /useAiAssistantConversation/)
  assert.match(source, /useAiAssistantConversation\(\{\s*activeFocus\s*\}\)/)
  assert.doesNotMatch(source, /askAiAssistant/)
  assert.match(source, /useAiAssistantFocus/)
  assert.match(source, /getSourceRoute/)
  assert.match(source, /查询测试用例、执行情况、版本统计、操作日志、人员或系统配置/)
  assert.match(source, /当前用例焦点：#\{\{\s*activeFocus\.id\s*\}\}/)
  assert.match(source, /统计口径/)
  assert.match(source, />来源</)
  assert.match(source, /router\.push\(route\)/)
  assert.match(source, /lastErrorCode === 'ai_model_not_configured' && isAdmin/)
  assert.doesNotMatch(source, /askAiChat|useAiChatConversation|useAiTestCaseContext/)
  assert.doesNotMatch(source, /selectedContextFields|contextFields|context_fields|test_case_id/)
  assert.doesNotMatch(source, /value="preconditions"|value="steps"|value="test_data"|value="expected"/)
})

test('shows a single-line streamed reply progress and follows streamed message updates only while open', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /const\s*\{[\s\S]*isWaitingForFirstAnswerChunk[\s\S]*replyStage[\s\S]*\}\s*=\s*useAiAssistantConversation/)
  assert.match(source, /<div v-if="isReplying && isWaitingForFirstAnswerChunk" class="chat-progress" aria-live="polite">/)
  assert.match(source, /class="chat-progress-dots" aria-hidden="true"/)
  assert.match(source, /<i><\/i>\s*<i><\/i>\s*<i><\/i>/)
  assert.doesNotMatch(source, /class="chat-message chat-message--assistant chat-thinking"/)
  assert.match(source, /\.chat-progress\s*\{[\s\S]*?background:\s*transparent[;\s]*[\s\S]*?box-shadow:\s*none/)
  assert.match(source, /@keyframes chat-progress-bounce/)
  assert.match(source, /watch\(messages,[\s\S]*?if \(isOpen\.value\)\s*\{[\s\S]*?scrollMessagesToBottom\(\)[\s\S]*?\}[\s\S]*?\{ deep: true \}/)
})

test('shows the updating processing detail in one clipped line below the reply stage', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /const\s*\{[\s\S]*replyProgressDetail[\s\S]*\}\s*=\s*useAiAssistantConversation/)
  assert.match(source, /<p v-if="replyProgressDetail" class="chat-progress-detail">/)
  assert.match(source, /\{\{ replyProgressDetail \}\}/)
  const detailStyles = source.match(/\.chat-progress-detail\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(detailStyles, /white-space:\s*nowrap/)
  assert.match(detailStyles, /overflow:\s*hidden/)
  assert.match(detailStyles, /text-overflow:\s*ellipsis/)
})

test('keeps wide Markdown tables readable with horizontal scrolling', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const assistantContentStyles = source.match(
    /\.chat-message--assistant \.chat-message-content\s*\{[\s\S]*?\n\}/,
  )?.[0] || ''
  const tableStyles = source.match(/\.chat-message-content :deep\(table\)\s*\{[\s\S]*?\n\}/)?.[0] || ''
  const cellStyles = source.match(/\.chat-message-content :deep\(th\),[\s\S]*?\n\}/)?.[0] || ''

  assert.match(assistantContentStyles, /overflow-x:\s*auto/)
  assert.match(tableStyles, /display:\s*table/)
  assert.match(tableStyles, /width:\s*max-content/)
  assert.match(tableStyles, /min-width:\s*100%/)
  assert.match(tableStyles, /table-layout:\s*auto/)
  assert.match(cellStyles, /white-space:\s*nowrap/)
  assert.match(cellStyles, /overflow-wrap:\s*normal/)
  assert.doesNotMatch(tableStyles, /max-width:/)
  assert.doesNotMatch(tableStyles, /table-layout:\s*fixed/)
  assert.doesNotMatch(cellStyles, /overflow-wrap:\s*anywhere/)
})

test('mounts exactly one shared widget inside the protected layout', () => {
  const source = readFileSync(layoutPath, 'utf8')

  assert.match(source, /import AiChatWidget from '\.\/AiChatWidget\.vue'/)
  assert.equal(source.match(/<AiChatWidget\s*\/>/g).length, 1)
})

test('renders assistant content as markdown while keeping user content as text', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /import\s+\{?\s*renderAiAssistantMarkdown\s*\}?\s+from\s+'@\/composables\/renderAiAssistantMarkdown'/)
  assert.match(source, /v-if="message\.role === 'assistant'"[\s\S]*v-html="renderAiAssistantMarkdown\(message\.content\)"/)
  assert.match(source, /v-else[\s\S]*\{\{\s*message\.content\s*\}\}/)
  assert.doesNotMatch(source, /v-html="message\.content"/)
})

test('presents the Xiaoao assistant welcome area and quick questions', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /class="chat-header-title"/)
  assert.match(source, />小奥AI助手</)
  assert.match(source, /开始一次数据查询/)
  assert.match(source, /你想了解什么？/)
  assert.match(source, /const quickQuestions = \['本周执行情况', '版本用例统计', '查看操作日志'\]/)
  assert.match(source, /@click="fillQuickQuestion\(question\)"/)
  assert.match(source, /linear-gradient\(135deg, #163d71, #265fae\)/)
})

test('keeps header controls legible and composer states visually distinct', () => {
  const source = readFileSync(widgetPath, 'utf8')

  assert.match(source, /\.chat-header-actions \.el-button\s*\{[\s\S]*?color:\s*#fff[;\s]*[\s\S]*?background:\s*transparent/)
  assert.match(source, /\.chat-header-actions \.el-button:focus-visible\s*\{[\s\S]*?outline:\s*2px solid/)
  assert.match(source, /\.chat-composer \.el-button:not\(\.is-disabled\)\s*\{[\s\S]*?background:\s*#2f70b4[;\s]*[\s\S]*?border-color:\s*#2f70b4/)
  const disabledComposerStyles = source.match(/\.chat-composer \.el-button\.is-disabled\s*\{[\s\S]*?\}/)?.[0] || ''
  assert.match(disabledComposerStyles, /background:\s*#eef2f6/)
  assert.match(disabledComposerStyles, /border-color:\s*#d8e0e8/)
  assert.match(disabledComposerStyles, /cursor:\s*not-allowed/)
})

test('keeps the one-row composer aligned with a 40px send button', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const sharedButtonStyles = source.match(/\.chat-composer \.el-button\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(source, /:rows="1"/)
  assert.match(sharedButtonStyles, /flex:\s*0 0 40px/)
  assert.match(sharedButtonStyles, /width:\s*40px/)
  assert.match(sharedButtonStyles, /height:\s*40px/)
  assert.match(sharedButtonStyles, /min-width:\s*40px/)
  assert.match(sharedButtonStyles, /padding:\s*0/)
})

test('uses accessible contrast for welcome helper text', () => {
  const source = readFileSync(widgetPath, 'utf8')

  const eyebrowStyles = source.match(/\.chat-empty-eyebrow\s*\{[\s\S]*?\}/)?.[0] || ''
  const capabilityStyles = source.match(/\.chat-empty-state p\s*\{[\s\S]*?\}/)?.[0] || ''
  assert.match(eyebrowStyles, /color:\s*#5f7188/)
  assert.match(capabilityStyles, /color:\s*#5f7188/)
})

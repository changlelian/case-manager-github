<template>
  <button
    v-if="!isOpen"
    ref="launcherRef"
    class="chat-launcher"
    type="button"
    aria-label="打开 AI 智能体"
    @click="openChat"
  >
    <el-icon><ChatDotRound /></el-icon>
  </button>

  <transition name="chat-panel">
    <section v-if="isOpen" class="chat-panel" role="dialog" aria-modal="false" aria-labelledby="ai-assistant-title">
      <header class="chat-header">
        <div class="chat-header-title">
          <el-icon aria-hidden="true"><ChatDotRound /></el-icon>
          <h2 id="ai-assistant-title">小奥AI助手</h2>
        </div>
        <div class="chat-header-actions">
          <el-button text circle aria-label="最小化 AI 智能体" @click="minimizeAndRestoreFocus">
            <el-icon><Minus /></el-icon>
          </el-button>
          <el-button text circle aria-label="关闭 AI 智能体" @click="closeAndRestoreFocus">
            <el-icon><Close /></el-icon>
          </el-button>
        </div>
      </header>

      <div ref="messagesRef" class="chat-messages" aria-live="polite">
        <div v-if="activeFocus" class="chat-focus">
          <span>当前用例焦点：#{{ activeFocus.id }}</span>
          <el-button link type="primary" @click="clearAssistantFocus">清除焦点</el-button>
        </div>

        <div v-if="messages.length === 0" class="chat-empty-state">
          <span class="chat-empty-eyebrow">开始一次数据查询</span>
          <h3>你想了解什么？</h3>
          <div class="chat-quick-questions">
            <button
              v-for="question in quickQuestions"
              :key="question"
              type="button"
              class="chat-quick-question"
              :disabled="isReplying"
              @click="fillQuickQuestion(question)"
            >
              {{ question }}
            </button>
          </div>
          <p>可以查询测试用例、执行情况、版本统计、操作日志、人员或系统配置。</p>
        </div>

        <div
          v-for="(message, index) in messages"
          :key="`${message.role}-${index}`"
          class="chat-message"
          :class="`chat-message--${message.role}`"
        >
          <div
            v-if="message.role === 'assistant'"
            class="chat-message-content"
            v-html="renderAiAssistantMarkdown(message.content)"
          ></div>
          <div v-else class="chat-message-content">{{ message.content }}</div>
          <div v-if="message.role === 'assistant' && message.basis" class="chat-message-basis">
            <span>统计口径</span>
            <p>{{ message.basis }}</p>
          </div>
          <div
            v-if="message.role === 'assistant' && getRoutableSources(message.sources).length"
            class="chat-message-sources"
          >
            <span>来源</span>
            <div class="chat-source-list">
              <button
                v-for="item in getRoutableSources(message.sources)"
                :key="`${item.source.kind}-${item.source.id}`"
                type="button"
                class="chat-source-card"
                @click="goToSource(item.route)"
              >
                {{ item.source.label }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="isReplying && isWaitingForFirstAnswerChunk" class="chat-progress" aria-live="polite">
          <div class="chat-progress-main">
            <span class="chat-progress-dots" aria-hidden="true"><i></i><i></i><i></i></span>
            <span>{{ replyStage || 'AI 正在思考…' }}</span>
          </div>
          <p v-if="replyProgressDetail" class="chat-progress-detail">{{ replyProgressDetail }}</p>
        </div>

        <div v-if="lastError" class="chat-error" role="alert">
          <span>{{ lastError }}</span>
          <div class="chat-error-actions">
            <el-button v-if="canRetry" link type="primary" @click="handleRetry">重试</el-button>
            <el-button
              v-if="lastErrorCode === 'ai_model_not_configured' && isAdmin"
              link
              type="primary"
              @click="goToAiModelManagement"
            >
              前往模型管理
            </el-button>
          </div>
        </div>
      </div>

      <footer class="chat-composer">
        <el-input
          ref="inputRef"
          v-model="draft"
          type="textarea"
          :rows="1"
          resize="none"
          placeholder="输入你的问题…"
          aria-label="向 AI 智能体提问"
          :disabled="isReplying"
          @keydown="handleKeydown"
        />
        <el-button
          type="primary"
          circle
          :disabled="isReplying || !draft.trim()"
          aria-label="发送问题"
          @click="handleSend"
        >
          <el-icon><Promotion /></el-icon>
        </el-button>
      </footer>
    </section>
  </transition>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ChatDotRound, Close, Minus, Promotion } from '@element-plus/icons-vue'
import { getSourceRoute } from '@/composables/aiAssistantSources'
import { renderAiAssistantMarkdown } from '@/composables/renderAiAssistantMarkdown'
import { useAiAssistantConversation } from '@/composables/useAiAssistantConversation'
import { useAiAssistantFocus } from '@/composables/useAiAssistantFocus'

const { activeFocus, clearFocus } = useAiAssistantFocus()
const {
  isOpen,
  draft,
  messages,
  isReplying,
  isWaitingForFirstAnswerChunk,
  replyStage,
  replyProgressDetail,
  lastError,
  lastErrorCode,
  canRetry,
  openChat: openConversationChat,
  closeChat,
  minimizeChat,
  sendMessage,
  retryLastMessage,
} = useAiAssistantConversation({ activeFocus })
const router = useRouter()
const inputRef = ref(null)
const messagesRef = ref(null)
const launcherRef = ref(null)
const savedMessagesScrollTop = ref(null)
const userRole = computed(() => localStorage.getItem('user_role') || '')
const isAdmin = computed(() => userRole.value === 'admin')
const quickQuestions = ['本周执行情况', '版本用例统计', '查看操作日志']

const focusInput = async () => {
  await nextTick()
  inputRef.value?.focus?.()
}

const fillQuickQuestion = async (question) => {
  if (!isReplying.value && typeof question === 'string') {
    draft.value = question
    await focusInput()
  }
}

const restoreLauncherFocus = async () => {
  await nextTick()
  launcherRef.value?.focus?.()
}

const scrollMessagesToBottom = async () => {
  await nextTick()
  const element = messagesRef.value

  if (element) {
    element.scrollTop = element.scrollHeight
  }
}

const saveMessagesScrollPosition = () => {
  const element = messagesRef.value
  savedMessagesScrollTop.value = element ? element.scrollTop : null
}

const restoreMessagesScrollPosition = async () => {
  await nextTick()
  const element = messagesRef.value

  if (element && savedMessagesScrollTop.value !== null) {
    element.scrollTop = savedMessagesScrollTop.value
  }
}

const getRoutableSources = (sources) => (Array.isArray(sources) ? sources : [])
  .map((source) => ({ source, route: getSourceRoute(source, userRole.value) }))
  .filter((item) => item.route)

const handleSend = async () => {
  const sending = sendMessage()
  await scrollMessagesToBottom()
  return sending
}

const handleRetry = async () => {
  const retrying = retryLastMessage()
  await scrollMessagesToBottom()
  return retrying
}

const openChat = async () => {
  openConversationChat()
  await restoreMessagesScrollPosition()
  await focusInput()
}

const minimizeAndRestoreFocus = async () => {
  saveMessagesScrollPosition()
  minimizeChat()
  await restoreLauncherFocus()
}

const closeAndRestoreFocus = async () => {
  savedMessagesScrollTop.value = null
  closeChat()
  await restoreLauncherFocus()
}

const clearAssistantFocus = () => {
  clearFocus()
}

const goToSource = (route) => {
  if (route) {
    router.push(route)
  }
}

const handleKeydown = (event) => {
  if (event.key === 'Escape' && isOpen.value) {
    closeAndRestoreFocus()
    return
  }

  if (
    event.currentTarget === window
    || event.isComposing
    || event.shiftKey
    || event.key !== 'Enter'
  ) {
    return
  }

  event.preventDefault()
  handleSend()
}

const goToAiModelManagement = () => {
  router.push('/settings/ai-models')
}

watch(isReplying, (replying, wasReplying) => {
  if (wasReplying && !replying && isOpen.value) {
    scrollMessagesToBottom()
    focusInput()
  }
})

watch(messages, () => {
  if (isOpen.value) {
    scrollMessagesToBottom()
  }
}, { deep: true })

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown)
  closeChat()
})
</script>

<style scoped>
.chat-launcher {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 3000;
  display: grid;
  width: 52px;
  height: 52px;
  place-items: center;
  border: 1px solid #e4e7ed;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 8px 24px rgb(15 23 42 / 18%);
  color: #409eff;
  cursor: pointer;
}

.chat-launcher .el-icon {
  font-size: 24px;
}

.chat-panel {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 3001;
  display: flex;
  width: min(440px, calc(100vw - 48px));
  height: min(720px, calc(100vh - 48px));
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #ebeef5;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 16px 40px rgb(15 23 42 / 20%);
}

.chat-header,
.chat-header-title,
.chat-header-actions,
.chat-focus,
.chat-error,
.chat-error-actions,
.chat-composer {
  display: flex;
  align-items: center;
}

.chat-header {
  justify-content: space-between;
  padding: 14px 16px;
  border-bottom: 1px solid #ebeef5;
  background: linear-gradient(135deg, #163d71, #265fae);
  color: #fff;
}

.chat-header h2 {
  margin: 0;
  color: inherit;
  font-size: 16px;
}

.chat-header-title {
  gap: 6px;
}

.chat-header-title .el-icon {
  flex: 0 0 auto;
  font-size: 18px;
}

.chat-header-actions {
  gap: 2px;
}

.chat-header-actions .el-button {
  color: #fff;
  background: transparent;
}

.chat-header-actions .el-button:hover,
.chat-header-actions .el-button:focus-visible {
  color: #fff;
  background: rgb(255 255 255 / 16%);
}

.chat-header-actions .el-button:focus-visible {
  outline: 2px solid #fff;
  outline-offset: 2px;
}

.chat-messages {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
  padding: 12px;
  background: #f7f9fc;
}

.chat-focus {
  justify-content: space-between;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid #d9ecff;
  border-radius: 8px;
  background: #ecf5ff;
  color: #409eff;
  font-size: 12px;
}

.chat-empty-state {
  width: 100%;
  max-width: 320px;
  margin: auto;
  color: #5f7188;
  font-size: 14px;
  line-height: 1.7;
  text-align: left;
}

.chat-empty-eyebrow {
  display: block;
  color: #5f7188;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: .04em;
}

.chat-empty-state h3 {
  margin: 2px 0 10px;
  color: #183b68;
  font-size: 22px;
  line-height: 1.3;
}

.chat-empty-state p {
  margin: 10px 0 0;
  color: #5f7188;
  font-size: 12px;
}

.chat-quick-questions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chat-quick-question {
  padding: 6px 9px;
  border: 1px solid #c9d8e9;
  border-radius: 999px;
  background: #fff;
  color: #2d5c8e;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  transition: border-color .16s ease, background-color .16s ease, color .16s ease;
}

.chat-quick-question:hover,
.chat-quick-question:focus-visible {
  border-color: #3775b5;
  background: #eef5fc;
  color: #1d4f82;
  outline: none;
}

.chat-message {
  width: fit-content;
  max-width: 82%;
  padding: 8px 10px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.5;
  white-space: pre-wrap;
}

.chat-message--user {
  align-self: flex-end;
  border-bottom-right-radius: 3px;
  background: #409eff;
  color: #fff;
}

.chat-message--assistant {
  align-self: flex-start;
  border-bottom-left-radius: 3px;
  background: #fff;
  box-shadow: 0 1px 3px rgb(15 23 42 / 8%);
  color: #303133;
}

.chat-message-content {
  white-space: pre-wrap;
}

.chat-message--assistant .chat-message-content {
  max-width: 100%;
  overflow-x: auto;
  white-space: normal;
}

.chat-message-content :deep(p),
.chat-message-content :deep(ul),
.chat-message-content :deep(ol) {
  margin: 0 0 3px;
}

.chat-message-content :deep(h1),
.chat-message-content :deep(h2),
.chat-message-content :deep(h3),
.chat-message-content :deep(h4),
.chat-message-content :deep(h5),
.chat-message-content :deep(h6),
.chat-message-content :deep(blockquote),
.chat-message-content :deep(pre) {
  margin: 0 0 4px;
}

.chat-message-content :deep(ul),
.chat-message-content :deep(ol) { padding-left: 18px; }
.chat-message-content :deep(li) { margin: 0; }
.chat-message-content :deep(li + li) { margin-top: 2px; }
.chat-message-content :deep(blockquote) {
  padding-left: 8px;
  border-left: 3px solid #b6cbe2;
  color: #60758d;
}
.chat-message-content :deep(table) {
  display: table;
  width: max-content;
  min-width: 100%;
  margin: 0 0 4px;
  table-layout: auto;
  border-collapse: collapse;
}
.chat-message-content :deep(th),
.chat-message-content :deep(td) {
  padding: 4px 6px;
  border: 1px solid #dbe4ee;
  white-space: nowrap;
  overflow-wrap: normal;
}
.chat-message-content :deep(code) {
  padding: 2px 5px;
  border-radius: 4px;
  background: #eef2f6;
  color: #31485f;
  font-size: .9em;
}
.chat-message-content :deep(pre) {
  overflow-x: auto;
  padding: 8px;
  border-radius: 6px;
  background: #172536;
  color: #e7eef7;
}
.chat-message-content :deep(pre code) { padding: 0; background: transparent; color: inherit; }
.chat-message-content :deep(a) { color: #2f70b4; text-decoration: underline; }

.chat-message-basis,
.chat-message-sources {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid #ebeef5;
  color: #606266;
  font-size: 12px;
}

.chat-message-basis > span,
.chat-message-sources > span {
  color: #909399;
  font-weight: 600;
}

.chat-message-basis p {
  margin: 2px 0 0;
}

.chat-source-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.chat-source-card {
  max-width: 100%;
  overflow: hidden;
  padding: 3px 7px;
  border: 1px solid #d9ecff;
  border-radius: 6px;
  background: #ecf5ff;
  color: #409eff;
  cursor: pointer;
  font: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chat-source-card:hover {
  background: #d9ecff;
}

.chat-progress {
  align-self: flex-start;
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 2px;
  min-height: 20px;
  padding: 2px 1px;
  background: transparent;
  box-shadow: none;
  color: #7b8798;
  font-size: 12px;
  line-height: 1.5;
}

.chat-progress-main {
  display: flex;
  align-items: center;
  gap: 6px;
}

.chat-progress-dots {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 12px;
}

.chat-progress-dots i {
  display: block;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #6b9ed2;
  animation: chat-progress-bounce .9s ease-in-out infinite;
}

.chat-progress-dots i:nth-child(2) { animation-delay: .12s; }
.chat-progress-dots i:nth-child(3) { animation-delay: .24s; }

.chat-progress-detail {
  max-width: 100%;
  margin: 0;
  overflow: hidden;
  color: #98a2b3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@keyframes chat-progress-bounce {
  0%, 60%, 100% { transform: translateY(0); opacity: .45; }
  30% { transform: translateY(-3px); opacity: 1; }
}

@media (prefers-reduced-motion: reduce) {
  .chat-progress-dots i { animation: none; opacity: .75; }
}

.chat-error {
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid #fde2e2;
  border-radius: 8px;
  background: #fef0f0;
  color: #f56c6c;
  font-size: 13px;
}

.chat-error-actions {
  flex: none;
}

.chat-composer {
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px;
  border-top: 1px solid #ebeef5;
  background: #fff;
}

.chat-composer .el-input {
  flex: 1;
}

.chat-composer .el-button {
  flex: 0 0 40px;
  width: 40px;
  min-width: 40px;
  height: 40px;
  padding: 0;
}

.chat-composer .el-input :deep(.el-textarea__inner):focus {
  border-color: #6b9ed2;
  box-shadow: 0 0 0 2px rgb(65 132 198 / 14%);
}

.chat-composer .el-button:not(.is-disabled) {
  flex: none;
  background: #2f70b4;
  border-color: #2f70b4;
}

.chat-composer .el-button.is-disabled {
  flex: none;
  border-color: #d8e0e8;
  background: #eef2f6;
  color: #9aaabd;
  cursor: not-allowed;
}

.chat-panel-enter-active,
.chat-panel-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.chat-panel-enter-from,
.chat-panel-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.98);
}

@media (max-width: 480px) {
  .chat-launcher {
    right: 12px;
    bottom: 12px;
  }

  .chat-panel {
    right: 12px;
    bottom: 12px;
    width: calc(100vw - 24px);
    height: min(720px, calc(100vh - 24px));
  }
}
</style>

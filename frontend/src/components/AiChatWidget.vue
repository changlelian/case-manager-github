<template>
  <button
    v-if="!isOpen"
    ref="launcherRef"
    class="chat-launcher"
    type="button"
    aria-label="打开 AI 问答"
    @click="openChat"
  >
    <el-icon><ChatDotRound /></el-icon>
  </button>

  <transition name="chat-panel">
    <section v-if="isOpen" class="chat-panel" role="dialog" aria-modal="false" aria-labelledby="ai-chat-title">
      <header class="chat-header">
        <h2 id="ai-chat-title">AI 问答</h2>
        <el-button text circle aria-label="关闭 AI 问答" @click="closeAndRestoreFocus">
          <el-icon><Close /></el-icon>
        </el-button>
      </header>

      <div ref="messagesRef" class="chat-messages" aria-live="polite">
        <div class="chat-context" :class="{ 'chat-context--inactive': !hasContext }">
          <template v-if="hasContext">
            <strong>正在引用当前用例</strong>
            <span>已选择 {{ selectedContextFields.length }} 个字段</span>
            <el-checkbox-group v-model="selectedContextFields" class="chat-context-fields">
              <el-checkbox value="preconditions">前置条件</el-checkbox>
              <el-checkbox value="steps">操作步骤</el-checkbox>
              <el-checkbox value="test_data">测试数据</el-checkbox>
              <el-checkbox value="expected">预期结果</el-checkbox>
            </el-checkbox-group>
            <span v-if="selectedContextFields.length === 0" class="chat-context-hint">
              未选择上下文字段，AI 将仅基于你的问题回答。
            </span>
          </template>
          <template v-else>
            请在测试用例查看或编辑窗口开启引用当前用例
          </template>
        </div>

        <div v-if="messages.length === 0" class="chat-empty-state">
          <template v-if="hasContext">
            已准备好当前测试用例的只读上下文，可以开始提问。
          </template>
          <template v-else>
            引用用例后，AI 只会读取你选中的字段，不会修改或保存用例内容。
          </template>
        </div>
        <div
          v-for="(message, index) in messages"
          :key="`${message.role}-${index}`"
          class="chat-message"
          :class="`chat-message--${message.role}`"
        >
          {{ message.content }}
          <div v-if="message.role === 'assistant' && message.contextFields?.length" class="chat-message-context">
            已引用：{{ formatContextFields(message.contextFields) }}
          </div>
        </div>
        <div v-if="isReplying" class="chat-message chat-message--assistant chat-thinking">
          AI 正在思考…
        </div>
        <div v-if="lastError" class="chat-error" role="alert">
          <span>{{ lastErrorCode === 'ai_model_not_configured' ? 'AI 服务尚未配置' : lastError }}</span>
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
          :rows="2"
          resize="none"
          :placeholder="hasContext ? '输入你的问题…' : '请先在当前测试用例中开启引用'"
          :disabled="isReplying || !hasContext"
          @keydown="handleKeydown"
        />
        <el-button
          type="primary"
          circle
          :disabled="isReplying || !hasContext || !draft.trim()"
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
import { ChatDotRound, Close, Promotion } from '@element-plus/icons-vue'
import { askAiChat } from '@/api/aiChat'
import { useAiChatConversation } from '@/composables/useAiChatConversation'
import { useAiTestCaseContext } from '@/composables/useAiTestCaseContext'

const { activeTestCaseId } = useAiTestCaseContext()
const {
  isOpen,
  draft,
  messages,
  isReplying,
  lastError,
  lastErrorCode,
  canRetry,
  openChat: openConversationChat,
  closeChat,
  sendMessage,
  retryLastMessage,
} = useAiChatConversation({ ask: askAiChat, activeTestCaseId })
const router = useRouter()
const inputRef = ref(null)
const messagesRef = ref(null)
const launcherRef = ref(null)
const selectedContextFields = ref([])
const contextFieldLabels = {
  preconditions: '前置条件',
  steps: '操作步骤',
  test_data: '测试数据',
  expected: '预期结果',
}
const defaultContextFields = Object.keys(contextFieldLabels)
const hasContext = computed(() => Number.isInteger(Number(activeTestCaseId.value)) && Number(activeTestCaseId.value) > 0)
const isAdmin = computed(() => localStorage.getItem('user_role') === 'admin')

const formatContextFields = (fields) => fields
  .map((field) => contextFieldLabels[field])
  .filter(Boolean)
  .join('、')

const focusInput = async () => {
  await nextTick()
  inputRef.value?.focus?.()
}

const scrollMessagesToBottom = async () => {
  await nextTick()
  const element = messagesRef.value

  if (element) {
    element.scrollTop = element.scrollHeight
  }
}

const handleSend = async () => {
  if (!hasContext.value) {
    return false
  }

  const sending = sendMessage({
    testCaseId: activeTestCaseId.value,
    contextFields: selectedContextFields.value,
  })
  await scrollMessagesToBottom()
  return sending
}

const handleRetry = async () => {
  const retrying = retryLastMessage({ testCaseId: activeTestCaseId.value })
  await scrollMessagesToBottom()
  return retrying
}

const openChat = () => {
  openConversationChat()
  if (hasContext.value) {
    focusInput()
  }
}

const closeAndRestoreFocus = async () => {
  closeChat()
  await nextTick()
  launcherRef.value?.focus?.()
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

watch(activeTestCaseId, (testCaseId) => {
  selectedContextFields.value = testCaseId ? [...defaultContextFields] : []
}, { immediate: true })

watch(isReplying, (replying, wasReplying) => {
  if (wasReplying && !replying && hasContext.value) {
    scrollMessagesToBottom()
    focusInput()
  }
})

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<style scoped>
.chat-launcher {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 1000;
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
  z-index: 1000;
  display: flex;
  width: 380px;
  height: 520px;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #ebeef5;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 16px 40px rgb(15 23 42 / 20%);
}

.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  border-bottom: 1px solid #ebeef5;
}

.chat-header h2 {
  margin: 0;
  color: #303133;
  font-size: 16px;
}

.chat-messages {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
  padding: 16px;
  background: #f7f9fc;
}

.chat-empty-state {
  margin: auto;
  color: #909399;
  font-size: 14px;
  line-height: 1.7;
  text-align: center;
}

.chat-context {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 12px;
  border: 1px solid #d9ecff;
  border-radius: 8px;
  background: #ecf5ff;
  color: #409eff;
  font-size: 12px;
  line-height: 1.45;
}

.chat-context--inactive {
  border-color: #f0f2f5;
  background: #fff;
  color: #909399;
}

.chat-context-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 5px 8px;
}

.chat-context-hint {
  color: #e6a23c;
}

.chat-message {
  width: fit-content;
  max-width: 82%;
  padding: 9px 12px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.55;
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

.chat-thinking {
  color: #909399;
}

.chat-message-context {
  margin-top: 5px;
  color: #909399;
  font-size: 12px;
}

.chat-error {
  display: flex;
  align-items: center;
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
  display: flex;
  flex: none;
  align-items: center;
}

.chat-composer {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 16px;
  border-top: 1px solid #ebeef5;
  background: #fff;
}

.chat-composer .el-input {
  flex: 1;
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
    height: min(520px, calc(100vh - 24px));
  }
}
</style>

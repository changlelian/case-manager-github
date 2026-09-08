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
        <div v-if="messages.length === 0" class="chat-empty-state">
          你好！我可以协助你了解测试管理平台的使用方式。
        </div>
        <div
          v-for="(message, index) in messages"
          :key="`${message.role}-${index}`"
          class="chat-message"
          :class="`chat-message--${message.role}`"
        >
          {{ message.content }}
        </div>
        <div v-if="isReplying" class="chat-message chat-message--assistant chat-thinking">
          AI 正在思考…
        </div>
      </div>

      <footer class="chat-composer">
        <el-input
          ref="inputRef"
          v-model="draft"
          type="textarea"
          :rows="2"
          resize="none"
          placeholder="输入你的问题…"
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
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ChatDotRound, Close, Promotion } from '@element-plus/icons-vue'
import { useAiChatDemo } from '@/composables/useAiChatDemo'

const {
  isOpen,
  draft,
  messages,
  isReplying,
  openChat: openDemoChat,
  closeChat,
  sendMessage,
} = useAiChatDemo()
const inputRef = ref(null)
const messagesRef = ref(null)
const launcherRef = ref(null)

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

const handleSend = () => {
  if (sendMessage()) {
    scrollMessagesToBottom()
  }
}

const openChat = () => {
  openDemoChat()
  focusInput()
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

watch(isReplying, (replying, wasReplying) => {
  if (wasReplying && !replying) {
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

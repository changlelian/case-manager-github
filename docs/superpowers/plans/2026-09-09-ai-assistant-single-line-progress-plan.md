# AI 助手单行处理进度 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 AI 正文开始流式输出前，于阶段提示下方显示一行会轮换更新的安全处理进度。

**Architecture:** 会话组合式函数维护当前阶段的进度短语、轮换计时器和清理逻辑，并把只读进度状态暴露给浮窗。浮窗将原来的进度区域拆为阶段行与单行详情行；详情行使用截断样式，因此不会累积历史或撑高窗口。

**Tech Stack:** Vue 3 Composition API、Node.js 内置测试运行器、Vite、CSS。

---

### Task 1: 为会话状态添加可轮换且可清理的处理进度

**Files:**
- Modify: `frontend/src/composables/useAiAssistantConversation.js:42-279`
- Test: `frontend/test/aiAssistantConversation.test.js`

- [ ] **Step 1: 写入失败的会话进度测试**

在 `frontend/test/aiAssistantConversation.test.js` 的流式会话测试旁新增测试，注入可控的 `setInterval` 与 `clearInterval`。测试依次触发 `planning`、手动执行保存的轮换回调、触发 `querying`、再发送第一个有效正文片段：

```js
assert.equal(chat.replyProgressDetail.value, '正在分析问题关键点…')
intervalHandler()
assert.equal(chat.replyProgressDetail.value, '正在确认查询范围…')
handlers.onStatus('querying')
assert.equal(chat.replyProgressDetail.value, '正在读取相关数据…')
handlers.onChunk('正文开始')
assert.equal(chat.replyProgressDetail.value, '')
assert.equal(clearCalls, 2)
```

- [ ] **Step 2: 运行该测试，确认它因进度状态尚未实现而失败**

Run: `node --test test/aiAssistantConversation.test.js`

Expected: 新测试失败，原因是 `replyProgressDetail` 不存在或进度短语未更新；现有测试保持通过。

- [ ] **Step 3: 实现阶段短语轮换和清理**

在 `useAiAssistantConversation` 中加入三组安全短语：

```js
const progressDetailMessages = {
  planning: ['正在分析问题关键点…', '正在确认查询范围…', '正在准备查询条件…'],
  querying: ['正在读取相关数据…', '正在汇总查询结果…', '正在核对统计口径…'],
  answering: ['正在整理回答结构…', '正在生成可读说明…', '正在补充数据依据…'],
}
```

添加 `replyProgressDetail`、保存计时器的局部变量，以及 `startReplyProgress(stage)` 和 `clearReplyProgress()`。`startReplyProgress` 先清除旧计时器、立即设置该阶段第一条短语，再每 1200ms 循环下一条；`clearReplyProgress` 清除计时器并置空文本。通过可选的 `setInterval` 与 `clearInterval` 依赖注入保持测试可控。提交请求时以 planning 启动，收到已知阶段事件时重置为新阶段；首个非空正文片段、请求完成/失败、关闭、最小化和上下文切换时清理。把 `replyProgressDetail` 加入返回对象。

- [ ] **Step 4: 运行会话测试，确认通过**

Run: `node --test test/aiAssistantConversation.test.js`

Expected: 所有会话测试通过，新测试证明短语会轮换、阶段切换会重置且首段正文会停止更新。

- [ ] **Step 5: 提交会话状态变更**

```bash
git add frontend/src/composables/useAiAssistantConversation.js frontend/test/aiAssistantConversation.test.js
git commit -m "feat: rotate safe assistant progress details"
```

### Task 2: 在浮窗中渲染单行详情并约束布局

**Files:**
- Modify: `frontend/src/components/AiChatWidget.vue:86-89, 143-152, 576-615`
- Test: `frontend/test/aiChatWidget.test.js`

- [ ] **Step 1: 写入失败的浮窗结构与样式测试**

在 `frontend/test/aiChatWidget.test.js` 的流式进度测试旁加入断言，要求组件从会话中解构 `replyProgressDetail`，并渲染详情元素：

```js
assert.match(source, /<p v-if="replyProgressDetail" class="chat-progress-detail">/)
assert.match(source, /\{\{ replyProgressDetail \}\}/)
assert.match(source, /\.chat-progress-detail\s*\{[\s\S]*?white-space:\s*nowrap/)
assert.match(source, /\.chat-progress-detail\s*\{[\s\S]*?overflow:\s*hidden/)
assert.match(source, /\.chat-progress-detail\s*\{[\s\S]*?text-overflow:\s*ellipsis/)
```

- [ ] **Step 2: 运行组件测试，确认它因详情行尚未存在而失败**

Run: `node --test test/aiChatWidget.test.js`

Expected: 新断言失败，指出 `replyProgressDetail`、详情元素和单行截断样式尚未存在。

- [ ] **Step 3: 实现两行进度容器与单行详情展示**

将 `AiChatWidget.vue` 的进度区域调整为下列结构，并从会话函数解构 `replyProgressDetail`：

```vue
<div v-if="isReplying && isWaitingForFirstAnswerChunk" class="chat-progress" aria-live="polite">
  <div class="chat-progress-main">
    <span class="chat-progress-dots" aria-hidden="true"><i></i><i></i><i></i></span>
    <span>{{ replyStage || 'AI 正在思考…' }}</span>
  </div>
  <p v-if="replyProgressDetail" class="chat-progress-detail">{{ replyProgressDetail }}</p>
</div>
```

将 `.chat-progress` 改为纵向布局，添加 `.chat-progress-main` 横向排列跳动点和阶段文字；为 `.chat-progress-detail` 添加 `margin: 0`、`max-width: 100%`、`overflow: hidden`、`white-space: nowrap` 和 `text-overflow: ellipsis`。保留三个点的动画、无障碍 live 区和首段正文到达后的隐藏条件。

- [ ] **Step 4: 运行组件测试，确认通过**

Run: `node --test test/aiChatWidget.test.js`

Expected: 所有组件测试通过，且新增测试确认详情行始终只有一行。

- [ ] **Step 5: 运行完整前端回归和生产构建**

Run: `node --test test/*.test.js && npm run build`

Expected: 全部前端测试通过，Vite 构建以退出码 0 完成；已有的大包体积警告如仍出现，只记录而不把它视为失败。

- [ ] **Step 6: 提交浮窗展示变更**

```bash
git add frontend/src/components/AiChatWidget.vue frontend/test/aiChatWidget.test.js
git commit -m "feat: show single-line assistant progress detail"
```

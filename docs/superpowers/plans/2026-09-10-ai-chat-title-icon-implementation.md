# 小奥 AI 助手标题图标 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在全局 AI 浮窗标题左侧加入聊天图标，并将标题改为“小奥AI助手”。

**Architecture:** 只修改现有 `AiChatWidget.vue` 的标题 DOM 与局部样式，复用组件已经导入并用于悬浮入口的 `ChatDotRound` 图标。源码结构测试负责锁定文案、无障碍属性和布局类名，避免后续回退。

**Tech Stack:** Vue 3、Element Plus、Node.js 内置 `node:test`、Vite。

---

### Task 1: 更新 AI 浮窗标题的结构、样式和回归测试

**Files:**
- Modify: `frontend/test/aiChatWidget.test.js:9-24,151-159`
- Modify: `frontend/src/components/AiChatWidget.vue:15-24,340-365`

- [x] **Step 1: 写入失败的组件源码断言**

在 `renders an accessible, always-on-top global AI assistant launcher and panel` 和 `presents the Xiaoao assistant welcome area and quick questions` 中，将旧标题断言替换为：

```js
assert.match(source, /class="chat-header-title"/)
assert.match(source, /aria-hidden="true"><ChatDotRound \/><\/el-icon>/)
assert.match(source, />小奥AI助手</)
```

- [x] **Step 2: 运行定向测试并确认失败**

Run: `node --test test/aiChatWidget.test.js`

Expected: FAIL，原因是现有组件仍使用“小奥用例AI助手”，且没有 `.chat-header-title` 容器。

- [x] **Step 3: 以最小改动实现标题区**

将标题区替换为：

```vue
<div class="chat-header-title">
  <el-icon aria-hidden="true"><ChatDotRound /></el-icon>
  <h2 id="ai-assistant-title">小奥AI助手</h2>
</div>
```

并将 `.chat-header-title` 纳入现有弹性布局选择器，新增：

```css
.chat-header-title {
  gap: 6px;
}

.chat-header-title .el-icon {
  flex: 0 0 auto;
  font-size: 18px;
}
```

保持 `.chat-header h2` 的 16px 字号、`id="ai-assistant-title"` 和右侧控制按钮不变。

- [x] **Step 4: 运行定向测试并确认通过**

Run: `node --test test/aiChatWidget.test.js`

Expected: PASS，所有 `AiChatWidget` 源码断言通过。

- [x] **Step 5: 运行完整前端验证**

Run: `node --test test/*.test.js && npm run build`

Expected: 110 个或更多前端测试全部通过，Vite 生产构建成功。

- [x] **Step 6: 提交实现**

```bash
git add frontend/src/components/AiChatWidget.vue frontend/test/aiChatWidget.test.js
git commit -m "feat: add icon to Xiaoao assistant title"
```

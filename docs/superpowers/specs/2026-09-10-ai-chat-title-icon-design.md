# 小奥 AI 助手标题图标设计

## 目标

让全局 AI 浮窗的品牌标识与右下角悬浮入口保持一致：标题显示为“小奥AI助手”，并在标题左侧显示聊天气泡图标。

## 范围

- 修改 `frontend/src/components/AiChatWidget.vue` 的浮窗标题区域。
- 复用已在悬浮入口使用的 `ChatDotRound` Element Plus 图标，不增加图片、接口或新的依赖。
- 标题图标使用白色、18px 尺寸，与标题文字垂直居中，间距为 6px。
- 保持最小化、关闭按钮与现有键盘/无障碍行为不变。

## 组件结构

标题元素继续作为 `aria-labelledby="ai-assistant-title"` 的目标。新增仅用于排版的标题容器，内部依次放置装饰性图标和 `h2`：

```vue
<div class="chat-header-title">
  <el-icon aria-hidden="true"><ChatDotRound /></el-icon>
  <h2 id="ai-assistant-title">小奥AI助手</h2>
</div>
```

图标设置 `aria-hidden="true"`，避免辅助技术重复朗读标题含义。

## 样式与兼容性

- `.chat-header-title` 使用弹性布局、垂直居中和 6px 间距。
- 图标固定为 18px，标题维持现有的 16px 字号与白色主题。
- 标题区不挤占右侧控制按钮，也不改变浮窗尺寸。

## 验证

- 更新组件源码断言，检查新标题、标题容器及 `ChatDotRound` 图标结构。
- 先运行该组件测试，再运行前端完整测试与生产构建。

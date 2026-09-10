# v3.0.0 发布说明与仪表盘更新展示 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将系统发布版本升级为 v3.0.0，并在仪表盘默认展示最新日期的更新内容、折叠历史日期内容。

**Architecture:** `Dashboard.vue` 继续以静态 `releaseNotes` 作为唯一更新说明数据源，通过计算属性按第一个条目的日期分成最新与历史两组。Element Plus `el-collapse` 承担历史内容的默认折叠和可访问的展开状态；README 与登录页仅更新版本文案和发布记录。

**Tech Stack:** Vue 3 Composition API、Element Plus、Node.js 内置 `node:test`、Vite、Markdown。

---

### Task 1: 编写 v3.0.0 发布说明与折叠展示的失败测试

**Files:**
- Modify: `frontend/test/dashboardReleaseNotes.test.js:8-34`
- Modify: `frontend/test/readmeReleaseNotes.test.js:8-24`
- Create: `frontend/test/loginVersion.test.js`

- [x] **Step 1: 将仪表盘源码断言调整为新行为**

将首个测试改为断言如下关键源码片段：

```js
assert.match(dashboardSource, /v-for="note in latestReleaseNotes"/)
assert.match(dashboardSource, /v-if="historicalReleaseNotes\.length"/)
assert.match(dashboardSource, /<el-collapse[^>]*v-model="activeReleaseHistory"/)
assert.match(dashboardSource, /const activeReleaseHistory = ref\(\[\]\)/)
assert.match(dashboardSource, /const latestReleaseDate = computed/)
assert.match(dashboardSource, /const latestReleaseNotes = computed/)
assert.match(dashboardSource, /const historicalReleaseNotes = computed/)
assert.match(dashboardSource, /v3\.0\.0/)
```

- [x] **Step 2: 将 README 测试改为验证 v3.0.0 与历史版本**

将测试名称改为 `documents the current v3.0.0 release while retaining v2.1.0 history`，断言 README 包含：

```js
'当前版本：**v3.0.0**',
'### v3.0.0（2026-09-10）',
'小奥 AI 助手',
'只读测试数据查询',
'模型与 Skill 管理',
'### v2.1.0（2026-09-02）',
```

- [x] **Step 3: 创建登录页版本断言**

创建 `frontend/test/loginVersion.test.js`：

```js
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const loginPath = fileURLToPath(new URL('../src/views/Login.vue', import.meta.url))

test('shows the current v3.0.0 version on the login page', () => {
  const loginSource = readFileSync(loginPath, 'utf8')

  assert.match(loginSource, /class="login-version">版本 v3\.0\.0<\/span>/)
})
```

- [x] **Step 4: 运行定向测试并确认失败**

Run: `node --test test/dashboardReleaseNotes.test.js test/readmeReleaseNotes.test.js test/loginVersion.test.js`

Expected: FAIL，因为当前仪表盘未区分最新和历史条目，README 与登录页仍为 v2.1.0，且登录页测试文件尚不存在。

### Task 2: 实现 v3.0.0 文案与仪表盘分组折叠

**Files:**
- Modify: `frontend/src/views/Dashboard.vue:155-170,185-250,732-804`
- Modify: `frontend/src/views/Login.vue:47-50`
- Modify: `README.md:3-50`

- [x] **Step 1: 向 `releaseNotes` 顶部加入 v3.0.0 条目**

在现有 v2.1.0 条目前加入两条 `2026-09-10 / v3.0.0` 记录：

```js
{
  date: '2026-09-10',
  version: 'v3.0.0',
  title: '小奥 AI 助手与只读查询',
  items: [
    '所有业务页面提供小奥 AI 助手浮窗入口；支持最小化后保留会话、Markdown 与流式回答、来源跳转，以及可横向滚动的数据表格。',
    'AI 支持基线库和执行库的测试用例、执行状态、分配情况、版本数量、统计与操作日志只读查询；项目或版本不明确时会给出可选范围。',
  ],
},
{
  date: '2026-09-10',
  version: 'v3.0.0',
  title: '模型、Skill 与用例详情体验',
  items: [
    '管理员可在系统内维护模型配置和多条 Markdown Skill 约束，回答时叠加通用与语义约束。',
    '用例详情的浏览模式支持成员备注维护，变更记录以更紧凑的时间线展示。',
  ],
},
```

- [x] **Step 2: 为最新与历史更新声明响应式分组状态**

在 `releaseNotes` 后增加：

```js
const activeReleaseHistory = ref([])
const latestReleaseDate = computed(() => releaseNotes[0]?.date || '')
const latestReleaseNotes = computed(() => releaseNotes.filter((note) => note.date === latestReleaseDate.value))
const historicalReleaseNotes = computed(() => releaseNotes.filter((note) => note.date !== latestReleaseDate.value))
```

- [x] **Step 3: 修改仪表盘模板为最新直显、历史折叠**

保留每个 `article.release-note` 的现有内容，但最新区循环改为 `latestReleaseNotes`。在其后仅当 `historicalReleaseNotes.length` 非零时，渲染：

```vue
<el-collapse v-if="historicalReleaseNotes.length" v-model="activeReleaseHistory" class="release-history">
  <el-collapse-item name="history">
    <template #title>
      <div class="release-history-title">
        <strong>历史更新</strong>
        <span>{{ historicalReleaseNotes[0].date }} · {{ historicalReleaseNotes[0].version }}</span>
      </div>
    </template>
    <div class="release-history-list">
      <article v-for="note in historicalReleaseNotes" :key="`${note.date}-${note.version}-${note.title}`" class="release-note">
        <time class="release-date">{{ note.date }}</time>
        <div class="release-note-main">
          <div class="release-note-title">
            <strong>{{ note.title }}</strong>
            <el-tag size="small" effect="plain">{{ note.version }}</el-tag>
          </div>
          <ul>
            <li v-for="item in note.items" :key="item">{{ item }}</li>
          </ul>
        </div>
      </article>
    </div>
  </el-collapse-item>
</el-collapse>
```

- [x] **Step 4: 添加折叠区域的局部样式**

在 `Dashboard.vue` 的更新说明样式旁增加 `.release-history`、`.release-history-title` 和 `.release-history-list` 样式：折叠标题保持 14px、深色文字、无额外边框；历史条目复用 `.release-note` 的网格布局并与最新区留出 8px 间距。移动端继续让 `.release-note` 单列显示。

- [x] **Step 5: 同步登录页与 README**

将 `Login.vue` 中的文案改为：

```vue
<span class="login-version">版本 v3.0.0</span>
```

将 README 顶部改为 `当前版本：**v3.0.0**`，在 `## 更新说明` 下、AI 智能体说明之前加入 `### v3.0.0（2026-09-10）`，按“小奥 AI 助手”“只读测试数据查询”“模型与 Skill 管理”“用例详情体验”四个小节写入与 `releaseNotes` 对应的用户可见内容，保留其后的 v2.1.0 原文。

- [x] **Step 6: 运行定向测试并确认通过**

Run: `node --test test/dashboardReleaseNotes.test.js test/readmeReleaseNotes.test.js test/loginVersion.test.js`

Expected: PASS，仪表盘、README 和登录页的 v3.0.0 断言全部通过。

- [x] **Step 7: 执行完整前端验证并提交**

Run: `node --test test/*.test.js && npm run build`

Expected: 前端测试全部通过，Vite 生产构建成功。

```bash
git add README.md frontend/src/views/Dashboard.vue frontend/src/views/Login.vue frontend/test/dashboardReleaseNotes.test.js frontend/test/readmeReleaseNotes.test.js frontend/test/loginVersion.test.js
git commit -m "feat: publish v3 release notes"
```

# 用例相关记录浏览态与分页日志 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让查看模式可发布成员备注，并在保留 Tab 的前提下以紧凑、分页方式展示大量用例变更记录。

**Architecture:** 后端用例日志详情接口返回带总数的分页对象，限制每页大小；前端请求并追加日志页。`TestCaseForm.vue` 保留现有两个 Tab，成员备注输入区在既有用例的浏览态可用，变更记录通过纯前端格式化函数将常见日志转换为中文结构化事件。

**Tech Stack:** Django REST Framework、Vue 3、Element Plus、Node.js 内置测试运行器、Django TestCase、Vite。

---

### Task 1: 分页返回当前用例的变更记录

**Files:**
- Modify: `backend/testcases/views.py:1391-1396`
- Test: `backend/testcases/tests.py`

- [ ] **Step 1: 写入失败的日志分页 API 测试**

在 `backend/testcases/tests.py` 新增 `TestCaseLogPaginationTest`：创建管理员、项目、版本和一个用例，再创建 55 条 `TestCaseLog`。测试请求 `/api/testcases/<id>/logs/?limit=20&offset=0`、`offset=20` 和 `offset=40`：

```python
self.assertEqual(response.status_code, status.HTTP_200_OK)
self.assertEqual(response.data['count'], 55)
self.assertEqual(len(response.data['results']), 20)
self.assertEqual(len(next_response.data['results']), 20)
self.assertEqual(len(last_response.data['results']), 15)
```

再请求 `limit=100`，断言最多返回 50 条，确保客户端不能请求无上限日志。

- [ ] **Step 2: 运行测试，确认它因旧接口返回数组而失败**

Run: `python manage.py test testcases.tests.TestCaseLogPaginationTest`

Expected: 失败信息指出响应没有 `count` 或 `results` 字段；现有测试不受影响。

- [ ] **Step 3: 实现受限分页响应**

将 `TestCaseViewSet.logs` 改为读取并规范化 `limit`、`offset`，默认 20、单页上限 50、offset 不小于 0：

```python
def logs(self, request, pk=None):
    test_case = self.get_object()
    try:
        limit = int(request.query_params.get('limit', 20))
    except (TypeError, ValueError):
        limit = 20
    try:
        offset = int(request.query_params.get('offset', 0))
    except (TypeError, ValueError):
        offset = 0
    limit = min(max(limit, 1), 50)
    offset = max(offset, 0)
    queryset = test_case.logs.all()
    return Response({
        'count': queryset.count(),
        'results': TestCaseLogSerializer(queryset[offset:offset + limit], many=True).data,
    })
```

保留 `get_object()`，因此现有用例访问权限继续生效。

- [ ] **Step 4: 运行日志分页测试，确认通过**

Run: `python manage.py test testcases.tests.TestCaseLogPaginationTest`

Expected: 新测试通过；首屏、下一页和 50 条上限均符合断言。

- [ ] **Step 5: 提交后端变更**

```bash
git add backend/testcases/views.py backend/testcases/tests.py
git commit -m "feat: paginate test case change logs"
```

### Task 2: 让浏览模式可发布备注并加载日志页

**Files:**
- Modify: `frontend/src/api/testcases.js:25-27`
- Modify: `frontend/src/views/testcases/TestCaseForm.vue:203-279, 373-385, 440-480`
- Create: `frontend/test/testCaseRelatedRecords.test.js`

- [ ] **Step 1: 写入失败的前端状态与接口测试**

创建 `frontend/test/testCaseRelatedRecords.test.js`，读取 API 与组件源码，要求：

```js
assert.match(apiSource, /export const getTestCaseLogs = \(id, params = \{\}\) =>/)
assert.match(formSource, /const canComment = computed\(\(\) => Boolean\(isExistingTestCase\.value\)\)/)
assert.match(formSource, /const logsTotal = ref\(0\)/)
assert.match(formSource, /const hasMoreLogs = computed\(\(\) => logs\.value\.length < logsTotal\.value\)/)
assert.match(formSource, /getTestCaseLogs\(props\.testCaseId, \{ limit: logsPageSize, offset \}\)/)
assert.match(formSource, /@click="loadMoreLogs"/)
```

- [ ] **Step 2: 运行测试，确认它因浏览态备注和分页状态尚未实现而失败**

Run: `node --test test/testCaseRelatedRecords.test.js`

Expected: 新测试失败，指出 API 参数、`logsTotal`、`hasMoreLogs`、`loadMoreLogs` 或浏览态备注条件尚不存在。

- [ ] **Step 3: 实现备注可用性与日志分页状态**

把 API 包装函数改为：

```js
export const getTestCaseLogs = (id, params = {}) => api.get(`testcases/${id}/logs/`, { params })
```

在 `TestCaseForm.vue` 中增加 `logsTotal`、`logsLoading`、`logsPageSize = 20` 和 `hasMoreLogs`。将 `fetchLogs` 改为接受 `{ append = false }`：首次 offset 为 0，加载更多时 offset 为 `logs.value.length`；将 `res.results || res` 作为页面记录以兼容数组响应，并使用 `res.count ?? page.length` 设置总数。新增 `loadMoreLogs`，调用 `fetchLogs({ append: true })`。

将备注权限改为：

```js
const canComment = computed(() => Boolean(isExistingTestCase.value))
```

保留服务端项目成员校验。把 `add-comment` 放在成员备注列表前，既有备注的编辑/删除在浏览态继续保持不可操作。

- [ ] **Step 4: 运行前端状态与接口测试，确认通过**

Run: `node --test test/testCaseRelatedRecords.test.js`

Expected: 测试通过，证明浏览态存在发布路径，日志分页参数与“加载更多”状态齐全。

- [ ] **Step 5: 提交前端状态变更**

```bash
git add frontend/src/api/testcases.js frontend/src/views/testcases/TestCaseForm.vue frontend/test/testCaseRelatedRecords.test.js
git commit -m "feat: allow view-mode notes and paged logs"
```

### Task 3: 优化变更记录 Tab 的事件层级与样式

**Files:**
- Modify: `frontend/src/views/testcases/TestCaseForm.vue:255-275, 760-850`
- Modify: `frontend/test/testCaseRelatedRecords.test.js`

- [ ] **Step 1: 扩展失败测试，要求紧凑事件与中文摘要结构**

在 `testCaseRelatedRecords.test.js` 增加断言：

```js
assert.match(formSource, /const logActionLabels = \{[\s\S]*Update: '更新用例'/)
assert.match(formSource, /const logFieldLabels = \{[\s\S]*assigned_to: '执行人'/)
assert.match(formSource, /const getLogDetails = \(content\) =>/)
assert.match(formSource, /class="log-event"/)
assert.match(formSource, /class="log-change-row"/)
assert.match(formSource, /v-if="hasMoreLogs"/)
assert.match(formSource, /\.log-container\s*\{[\s\S]*?padding:\s*0/)
assert.doesNotMatch(formSource, /\.log-container\s*\{[\s\S]*?max-height:\s*300px/)
```

- [ ] **Step 2: 运行测试，确认它因旧的大卡片和原始日志文本而失败**

Run: `node --test test/testCaseRelatedRecords.test.js`

Expected: 新断言失败，指出中文映射、结构化事件行、加载更多或取消固定滚动区尚未存在。

- [ ] **Step 3: 实现紧凑时间轴和日志摘要函数**

在组件脚本中加入动作和字段中文映射：

```js
const logActionLabels = {
  Create: '新建了用例', Update: '更新了用例', Import: '导入了用例',
  Delete: '移入了回收站', Restore: '恢复了用例',
}
const logFieldLabels = {
  title: '标题', module: '模块', test_item: '测试项', priority: '优先级',
  type: '用例类型', status: '执行状态', assigned_to: '执行人',
  preconditions: '前置条件', steps: '测试步骤', test_data: '测试数据', expected: '预期结果',
}
```

`getLogDetails(content)` 必须逐行识别 `field: before -> after`、`Assigned to <name>`、`Imported from version <id>`、创建/回收站/恢复短语；返回 `{ field, before, after, summary }`。未知非空文本返回 `{ summary: content }`，确保旧日志仍可读。

用无 `el-card` 的 `.log-event` 作为 `el-timeline-item` 内容，显示操作者、中文动作、时间和 `log-change-row`；将 `logs.length === 0` 替换为 `el-empty`。底部渲染：

```vue
<div v-if="hasMoreLogs" class="log-load-more">
  <el-button link type="primary" :loading="logsLoading" @click="loadMoreLogs">加载更多记录</el-button>
</div>
```

移除 `.log-container` 的 `max-height` 和 `overflow-y`，添加紧凑事件、动作标签、字段列、旧值/新值和加载更多的 scoped CSS；保留 `el-timeline` 和对话框外层滚动。

- [ ] **Step 4: 运行前端相关记录测试，确认通过**

Run: `node --test test/testCaseRelatedRecords.test.js`

Expected: 新测试通过，表明 Tab 仍在、浏览态备注入口存在、变更记录使用中文结构化事件并按页追加。

- [ ] **Step 5: 运行完整回归与构建**

Run: `python manage.py test testcases && node --test test/*.test.js && npm run build`

Expected: 后端 testcases 测试、全部前端测试和 Vite 构建全部成功；已有大包体积警告如继续出现，只记录而不视为失败。

- [ ] **Step 6: 提交视觉优化变更**

```bash
git add frontend/src/views/testcases/TestCaseForm.vue frontend/test/testCaseRelatedRecords.test.js
git commit -m "feat: compact test case change history"
```

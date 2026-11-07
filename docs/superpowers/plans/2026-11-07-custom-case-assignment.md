# 自定义用例分配 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在当前执行版本中跨模块选择用例并安全分配给项目成员。

**Architecture:** 新增独立后端 ViewSet 承担列表、预览和确认；签名令牌保护预览到提交之间的状态。新增前端页签组件保存跨页选择。原模块分配接口保持原样。

**Tech Stack:** Django REST Framework、Django signing、Vue 3、Element Plus、Node test runner。

---

### Task 1: 后端自定义分配接口

**Files:** Create `backend/testcases/custom_assignment.py`; modify `backend/config/urls.py`; test `backend/testcases/test_custom_assignment.py`。

- [ ] **Step 1: 写失败测试。** 创建两个项目、执行版和基线版、多个用例、项目成员及非成员，断言列表作用域、预览不写数据库、确认更新、已有结果保护、过期/变化令牌与权限。示例核心断言：

```python
preview = client.post('/api/custom-assignments/preview/', payload, format='json')
assert preview.status_code == 200
assert TestCase.objects.get(pk=case.pk).assigned_to_id is None
confirm = client.post('/api/custom-assignments/confirm/', {'preview_token': preview.data['preview_token']}, format='json')
assert confirm.status_code == 200
```

- [ ] **Step 2: 运行 `python backend/manage.py test testcases.test_custom_assignment -v 2`，确认因路由不存在而失败。**
- [ ] **Step 3: 实现三个 action。** 列表通过 `StandardResultsSetPagination` 分页；预览以 `django.core.signing.dumps` 签名用例快照；确认用 `signing.loads(..., max_age=300)`、`transaction.atomic()`、`select_for_update()` 与当前状态逐项比较，按需更新用例、日志和通知。

```python
router.register(r'custom-assignments', CustomAssignmentViewSet, basename='custom-assignment')
# preview payload: {project_id, version_id, user_id, case_ids, include_executed}
# confirm payload: {preview_token, reset_executed}
```

- [ ] **Step 4: 重跑新测试及 `python backend/manage.py test testcases -v 1`，保持原分配测试通过。**

### Task 2: 前端页签

**Files:** Create `frontend/src/api/customAssignments.js`, `frontend/src/views/testcases/CustomAssignment.vue`; modify `frontend/src/views/testcases/TaskAssignment.vue`; test `frontend/test/customAssignment.test.js`。

- [ ] **Step 1: 写失败测试。** 验证新页签只在可分配角色中显示、组件请求绑定当前项目/版本、跨页选择独立于表格页、已有结果必须明确确认、确认成功触发统计刷新。

```js
assert.match(source, /label="自定义分配"/)
assert.match(source, /<CustomAssignment/)
assert.match(clientSource, /custom-assignments\/preview\//)
```

- [ ] **Step 2: 运行 `node --test test/customAssignment.test.js`，确认新界面和客户端不存在而失败。**
- [ ] **Step 3: 写 API 客户端及页签组件。** 组件加载筛选结果和项目成员，使用 Map 按 ID 保存跨页选择，展示选择区、预览及重置确认；标题调用父页已有只读详情；提交成功 emit `assigned`。父页只新增页签及两个事件绑定。

```vue
<el-tab-pane v-if="canAssign" label="自定义分配" name="custom">
  <CustomAssignment :project-id="projectId" :version-id="versionId" :active="activeTab === 'custom'" @assigned="fetchStats" @open-case="openCaseDetail" />
</el-tab-pane>
```

- [ ] **Step 4: 运行前端新测试、`node --test` 与 `npm run build`，确认无回归。**

### Task 3: 端到端验证与范围检查

**Files:** 仅检查本计划列出的功能文件及文档。

- [ ] **Step 1: 用测试库验证跨模块、跨页、成员选择、预览及重置确认。**
- [ ] **Step 2: 运行 `git diff --check`、检查 `git diff --stat`，确认原模块分配和其他功能未改。**
- [ ] **Step 3: 提交本功能文件，记录验证结果。**

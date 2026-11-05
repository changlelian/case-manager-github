# Member Execution Case Detail Dialog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clicking a case title in the member/priority list opens the existing case detail dialog without navigating or closing the list.

**Architecture:** Keep the current member/priority `el-dialog` and its table state in `TaskAssignment.vue`. Replace the external `router-link` with a text button, and mount the existing `TestCaseForm` as a sibling dialog in `view` mode, controlled by a separate visible flag and selected case ID. No backend or route changes.

**Tech Stack:** Vue 3, Element Plus, Vite, Node.js built-in test runner.

---

### Task 1: Lock in the interaction with a failing regression test

**Files:**
- Create: `frontend/test/taskAssignmentCaseDetailDialog.test.js`
- Test: `frontend/src/views/testcases/TaskAssignment.vue`
- Test: `frontend/src/views/testcases/TestCaseForm.vue`

- [ ] **Step 1: Write the failing test**

```js
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const source = readFileSync(fileURLToPath(new URL('../src/views/testcases/TaskAssignment.vue', import.meta.url)), 'utf8')
const formSource = readFileSync(fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url)), 'utf8')

test('member case title opens an in-page detail dialog without navigation', () => {
  assert.match(source, /@click="openCaseDetail\(row\.id\)"/)
  assert.doesNotMatch(source, /target="_blank"/)
  assert.doesNotMatch(source, /<router-link[\s\S]*?row\.title[\s\S]*?<\/router-link>/)
})

test('case detail is a separate view-mode dialog while the member list remains mounted', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?v-model:visible="caseDetailVisible"[\s\S]*?:mode="'view'"[\s\S]*?:test-case-id="selectedCaseId"/)
  assert.match(source, /const openCaseDetail = \(caseId\) => \{[\s\S]*?selectedCaseId\.value = caseId[\s\S]*?caseDetailVisible\.value = true/)
})

test('assignment detail hides the edit action without changing other detail entrances', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?:show-edit-action="false"[\s\S]*?\/>/)
  assert.match(formSource, /showEditAction:\s*\{[\s\S]*?default:\s*true/)
  assert.match(formSource, /v-if="showEditAction"[^>]*>编辑用例<\/el-button>/)
})

test('each selected case gets its own detail instance so stale loads cannot replace another case', () => {
  assert.match(source, /<TestCaseForm[\s\S]*?:key="selectedCaseId"[\s\S]*?\/>/)
})

test('closing the detail does not change its key before Element Plus finishes closing', () => {
  assert.doesNotMatch(source, /@close="closeCaseDetail"/)
  assert.doesNotMatch(source, /const closeCaseDetail =/)
})
```

- [ ] **Step 2: Run the test and confirm RED**

Run: `cd frontend; node --test test/taskAssignmentCaseDetailDialog.test.js`
Expected: failing assertions because `openCaseDetail` and the sibling `TestCaseForm` do not exist yet.

### Task 2: Reuse the existing detail dialog and verify GREEN

**Files:**
- Modify: `frontend/src/views/testcases/TaskAssignment.vue`
- Modify: `frontend/src/views/testcases/TestCaseForm.vue`
- Test: `frontend/test/taskAssignmentCaseDetailDialog.test.js`

- [ ] **Step 1: Replace the title link**

```vue
<el-button type="primary" link @click="openCaseDetail(row.id)">
  {{ row.title }}
</el-button>
```

- [ ] **Step 2: Mount a sibling view-mode dialog after the member-list `el-dialog`**

```vue
<TestCaseForm
  :key="selectedCaseId"
  v-model:visible="caseDetailVisible"
  :mode="'view'"
  :test-case-id="selectedCaseId"
  :show-edit-action="false"
/>
```

- [ ] **Step 3: Add state, handlers, and import in `<script setup>`**

```js
import TestCaseForm from './TestCaseForm.vue'

const caseDetailVisible = ref(false)
const selectedCaseId = ref(null)

const openCaseDetail = (caseId) => {
  selectedCaseId.value = caseId
  caseDetailVisible.value = true
}
```

The existing `detailsDialogVisible`, `detailCases`, table sorting, and list loading remain untouched. Do not change route definitions. The case ID key isolates pending asynchronous loads of different cases. Keep the ID stable during the close transition; the next open overwrites it. Clearing the key in `@close` can mount a blank dialog before Element Plus emits `update:modelValue(false)`.

- [ ] **Step 4: Make the edit action optional in the shared form**

```vue
<el-button v-if="showEditAction" type="primary" @click="switchToEditMode" size="large" :disabled="!canEdit">编辑用例</el-button>
```

```js
showEditAction: {
  type: Boolean,
  default: true
}
```

This entry disables the action because it intentionally stays in view mode; the default keeps other entrances unchanged.

- [ ] **Step 5: Run targeted test and confirm GREEN**

Run: `cd frontend; node --test test/taskAssignmentCaseDetailDialog.test.js`
Expected: 5 tests pass, 0 fail.

### Task 3: Regression verification and handoff

**Files:**
- Verify: `frontend/src/views/testcases/TaskAssignment.vue`
- Verify: `frontend/src/views/testcases/TestCaseForm.vue`
- Verify: `frontend/test/taskAssignmentCaseDetailDialog.test.js`
- Verify: `docs/superpowers/specs/2026-11-05-task-assignment-case-detail-dialog-design.md`

- [ ] **Step 1: Run all frontend tests**

Run: `cd frontend; node --test`
Expected: all tests pass, including the new test.

- [ ] **Step 2: Build frontend**

Run: `cd frontend; npm run build`
Expected: Vite build exits 0.

- [ ] **Step 3: Check scope and whitespace**

Run: `git status --short` and `git diff --check`
Expected: only the plan, clarified spec, two components, and test are changed; no whitespace errors.

- [ ] **Step 4: Commit the implementation**

```text
git add -- frontend/src/views/testcases/TaskAssignment.vue frontend/src/views/testcases/TestCaseForm.vue frontend/test/taskAssignmentCaseDetailDialog.test.js docs/superpowers/specs/2026-11-05-task-assignment-case-detail-dialog-design.md docs/superpowers/plans/2026-11-05-task-assignment-case-detail-dialog.md
git diff --cached --check
git commit -m "fix: open assignment case details in place"
```

# AI Baseline Execution Statistics and Composer Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow the read-only AI assistant to summarize accessible baseline-library and execution-library cases, while keeping the two-row composer aligned with a 52×52px send button.

**Architecture:** The AI tool layer will remove the execution-library-only queryset restriction and expose both accessible version categories in its scope selector, preserving ambiguity protection for duplicate project/version names. The Vue widget will retain its existing two-row textarea and apply a shared fixed control height only to the send button.

**Tech Stack:** Django ORM and Django `TestCase`; Vue 3 with Element Plus; Node built-in test runner; Vite.

---

### Task 1: Define the backend regression cases

**Files:**
- Modify: `backend/ai_assistant/tests.py:2170-2520`
- Test: `backend/ai_assistant/tests.py:AiAssistantToolTests`

- [x] **Step 1: Write failing tests for baseline-library execution statistics and scope resolution**

Add these test methods to `AiAssistantToolTests`, using the existing `visible_baseline`, `case_version`, `visible_project`, and `member` fixture values:

```python
def test_execution_summary_includes_accessible_baseline_cases(self):
    result = execute_tool(
        self.member,
        'execution_summary',
        {
            'project_id': self.visible_project.pk,
            'version_id': self.case_version.pk,
        },
    )

    self.assertEqual(result['metrics'], {
        'total': 1,
        'status_counts': {'pass': 0, 'fail': 0, 'na': 0, 'pending': 1},
        'assigned': 0,
        'unassigned': 1,
        'group_by': 'status',
    })
    self.assertEqual(result['records'], [
        {'group': {'status': 'pending'}, 'case_count': 1},
    ])
    self.assertEqual(
        {(source['kind'], source['id']) for source in result['sources']},
        {('execution', self.visible_baseline.pk)},
    )

def test_resolve_named_execution_scope_matches_an_accessible_baseline_version(self):
    self.assertEqual(
        assistant_tools.resolve_named_execution_scope(
            self.member,
            '查询 Visible project 的 Visible baseline V1 执行情况',
        ),
        {
            'project_id': self.visible_project.pk,
            'version_id': self.case_version.pk,
        },
    )
```

Rename `test_execution_scope_options_lists_only_accessible_execution_versions` to `test_execution_scope_options_lists_accessible_baseline_and_execution_versions`, then make it expect both accessible versions and each version has `id`, `name`, and `library_type` values of `执行库` or `基线库`.

- [x] **Step 2: Run the focused backend tests and verify they fail**

Run:

```powershell
cd backend
python manage.py test ai_assistant.tests.AiAssistantToolTests.test_execution_summary_includes_accessible_baseline_cases ai_assistant.tests.AiAssistantToolTests.test_resolve_named_execution_scope_matches_an_accessible_baseline_version ai_assistant.tests.AiAssistantToolTests.test_execution_scope_options_lists_accessible_baseline_and_execution_versions -v 2
```

Expected: the baseline summary reports zero cases, the named baseline resolver returns `None`, and scope options omit the baseline version and `library_type` field.

- [x] **Step 3: Extend the duplicate-name ambiguity regression**

In `test_resolve_named_execution_scope_requires_one_accessible_pair`, create an accessible baseline `Version` in `self.visible_project` with the same `name` as `self.dev_version`, then assert that querying that shared project/version name returns `None`.

- [x] **Step 4: Run the ambiguity test and verify it fails**

Run:

```powershell
cd backend
python manage.py test ai_assistant.tests.AiAssistantToolTests.test_resolve_named_execution_scope_requires_one_accessible_pair -v 2
```

Expected: it fails because the resolver currently excludes baseline versions and incorrectly returns the execution-library version.

### Task 2: Implement bounded baseline and execution-library statistics

**Files:**
- Modify: `backend/ai_assistant/assistant_tools.py:175-232`
- Modify: `backend/ai_assistant/assistant_tools.py:518-590`
- Test: `backend/ai_assistant/tests.py:AiAssistantToolTests`

- [x] **Step 1: Remove the execution-library-only case filter**

Replace the initial queryset in `execution_summary` with:

```python
queryset = accessible_test_cases_for_agent(user)
```

Change its basis text to state that it summarizes accessible baseline-library and execution-library test-case status and assignee data, without triggering execution or writes.

- [x] **Step 2: Return both accessible version categories with a safe label**

In `execution_scope_options`, use `accessible_versions(user)` without a category filter. Fetch `id`, `name`, and `category` for each version and serialize each version as:

```python
{
    'id': version['id'],
    'name': version['name'],
    'library_type': Version.Category(version['category']).label,
}
```

Update the docstring and basis text to say that the bounded selector covers baseline and execution libraries. Keep existing project/version limits and source references unchanged.

- [x] **Step 3: Resolve named scopes across both libraries without guessing**

In `resolve_named_execution_scope`, query `accessible_versions(user)` without the `DEV_LIBRARY` filter. Keep the current name normalization and early `None` return when more than one accessible project/version pair matches.

- [x] **Step 4: Run the focused backend regressions and verify they pass**

Run:

```powershell
cd backend
python manage.py test ai_assistant.tests.AiAssistantToolTests.test_execution_summary_includes_accessible_baseline_cases ai_assistant.tests.AiAssistantToolTests.test_resolve_named_execution_scope_matches_an_accessible_baseline_version ai_assistant.tests.AiAssistantToolTests.test_execution_scope_options_lists_accessible_baseline_and_execution_versions ai_assistant.tests.AiAssistantToolTests.test_resolve_named_execution_scope_requires_one_accessible_pair -v 2
```

Expected: all four tests pass; no test case, version, assignment, or status is written by the tool calls.

- [x] **Step 5: Commit the backend feature and regressions**

```powershell
git add backend/ai_assistant/assistant_tools.py backend/ai_assistant/tests.py
git commit -m "feat: summarize baseline library execution status"
```

### Task 3: Define the composer alignment regression

**Files:**
- Modify: `frontend/test/aiChatWidget.test.js:150-180`
- Test: `frontend/test/aiChatWidget.test.js`

- [x] **Step 1: Write a failing source-level UI regression test**

Add this test:

```javascript
test('keeps the two-row composer aligned with a 52px send button', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const sharedButtonStyles = source.match(/\.chat-composer \.el-button\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(source, /:rows="2"/)
  assert.match(sharedButtonStyles, /flex:\s*0 0 52px/)
  assert.match(sharedButtonStyles, /width:\s*52px/)
  assert.match(sharedButtonStyles, /height:\s*52px/)
  assert.match(sharedButtonStyles, /min-width:\s*52px/)
  assert.match(sharedButtonStyles, /padding:\s*0/)
})
```

- [x] **Step 2: Run the frontend test and verify it fails**

Run:

```powershell
cd frontend
node --test test/aiChatWidget.test.js
```

Expected: the new test fails because the shared composer button rule does not yet define the fixed 52px dimensions.

### Task 4: Implement the fixed 52px send control

**Files:**
- Modify: `frontend/src/components/AiChatWidget.vue:671-701`
- Test: `frontend/test/aiChatWidget.test.js`

- [x] **Step 1: Add one shared composer button sizing rule**

Immediately after the `.chat-composer .el-input` rule, add:

```css
.chat-composer .el-button {
  flex: 0 0 52px;
  width: 52px;
  min-width: 52px;
  height: 52px;
  padding: 0;
}
```

Leave `:rows="2"`, the composer gap, the enabled colors, disabled colors, and the existing `align-items: flex-end` behavior unchanged.

- [x] **Step 2: Run the frontend test and verify it passes**

Run:

```powershell
cd frontend
node --test test/aiChatWidget.test.js
```

Expected: all widget source-level tests pass, including the 52px alignment regression.

- [x] **Step 3: Commit the UI change and regression test**

```powershell
git add frontend/src/components/AiChatWidget.vue frontend/test/aiChatWidget.test.js
git commit -m "fix: align AI chat send button with composer"
```

### Task 5: Verify the integrated feature

**Files:**
- Verify: `backend/ai_assistant/tests.py`
- Verify: `frontend/test/aiChatWidget.test.js`
- Verify: `frontend/src/components/AiChatWidget.vue`

- [x] **Step 1: Run the full AI assistant backend suite**

Run:

```powershell
cd backend
python manage.py test ai_assistant -v 2
```

Expected: the AI assistant suite completes with zero failures.

- [x] **Step 2: Run widget tests and the frontend production build**

Run:

```powershell
cd frontend
node --test test/aiChatWidget.test.js
npm run build
```

Expected: widget tests pass and Vite exits with code 0.

- [x] **Step 3: Inspect the final diff and worktree status**

Run:

```powershell
git diff main...HEAD --check
git status --short
```

Expected: no whitespace errors; only intended commits and no unstaged implementation files.

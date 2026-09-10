# Semantic Execution Scope Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve ambiguous project/version mentions in execution questions through the existing model planner, then run the requested safe, read-only statistic instead of wrongly returning a scope table.

**Architecture:** Preserve the unique exact-name resolver as the fast path. If it cannot resolve an execution question that contains both accessible project and version references, send a bounded permission-filtered candidate list with the existing planner request; validate the returned scope pair before any tool executes. Keep project-only and unscoped questions on the current clarification path.

**Tech Stack:** Django, Django TestCase, DRF plan serializer, requests-compatible OpenAI planner API.

---

## File structure

- Modify: `backend/ai_assistant/assistant_tools.py` — construct safe, flat scope candidates from `accessible_versions()`.
- Modify: `backend/ai_assistant/assistant_service.py` — route ambiguous requests to the planner, send candidates, cache by candidates, and validate selection.
- Modify: `backend/ai_assistant/tests.py` — add prefix-version and invalid-plan regressions.

### Task 1: Define the safe semantic candidate contract

**Files:**

- Modify: `backend/ai_assistant/tests.py:2467-2508`
- Modify: `backend/ai_assistant/assistant_tools.py:516-595`

- [x] **Step 1: Write the failing candidate-contract test**

Add a tool-level test that calls a not-yet-existing helper with an accessible project and an execution version name:

```python
def test_semantic_execution_scope_candidates_are_bounded_and_permission_filtered(self):
    candidates = assistant_tools.semantic_execution_scope_candidates(
        self.member,
        '查询 Visible project 执行库 Visible execution V1 都分给谁了',
    )
    self.assertEqual(candidates, [{
        'project_id': self.visible_project.pk,
        'project_name': 'Visible project',
    'version_id': self.dev_version.pk,
    'version_name': 'Visible execution V1',
        'library_type': '执行库',
    }])
    self.assertEqual(
        assistant_tools.semantic_execution_scope_candidates(
            self.member, '查询 Visible project 的执行情况',
        ),
        [],
    )
```

- [x] **Step 2: Run it and verify RED**

Run `python manage.py test ai_assistant.tests.AiAssistantToolTests.test_semantic_execution_scope_candidates_are_bounded_and_permission_filtered -v 2`.

Expected: `AttributeError` because `semantic_execution_scope_candidates` does not exist.

- [x] **Step 3: Implement the minimal candidate helper**

Extract the existing project/version bounded iteration shared by `execution_scope_options()` and add this helper:

```python
def semantic_execution_scope_candidates(user, question):
    normalized_question = _normalize_execution_scope_name(question)
    if not normalized_question:
        return []
    candidates = []
    for row in _bounded_execution_scope_rows(user):
        project_name = _normalize_execution_scope_name(row['project_name'])
        version_name = _normalize_execution_scope_name(row['version_name'])
        if project_name in normalized_question and version_name in normalized_question:
            candidates.append({
                'project_id': row['project_id'],
                'project_name': row['project_name'],
                'version_id': row['version_id'],
                'version_name': row['version_name'],
                'library_type': Version.Category(row['category']).label,
            })
    return candidates
```

It must use `accessible_versions()` and existing limits, and only return project ID/name, version ID/name, and library type. `execution_scope_options()` output remains unchanged.

- [x] **Step 4: Verify the helper and old matching behavior**

Run `python manage.py test ai_assistant.tests.AiAssistantToolTests.test_semantic_execution_scope_candidates_are_bounded_and_permission_filtered ai_assistant.tests.AiAssistantToolTests.test_execution_scope_options_lists_accessible_baseline_and_execution_versions ai_assistant.tests.AiAssistantToolTests.test_resolve_named_execution_scope_requires_one_accessible_pair -v 2`.

Expected: all three tests pass.

### Task 2: Send ambiguous scope candidates through the existing planner

**Files:**

- Modify: `backend/ai_assistant/tests.py:3022-3077`
- Modify: `backend/ai_assistant/assistant_service.py:28-105,446-752`

- [x] **Step 1: Write the failing service regression test**

In `AiAssistantServiceTests`, create a baseline version named `Assistant V` beside the existing execution version `Assistant V1`. Ask `Assistant private project 执行库 Assistant V1 都分给谁了`; the baseline name must be a prefix of the execution version. Mock a planner response using the execution version with `execution_summary` and `group_by: "assignee"`. Assert its first model payload includes both safe candidates, in ID order:

```python
self.assertNotIn('execution_scope', planner_payload)
self.assertEqual(planner_payload['execution_scope_candidates'], [{
    'project_id': self.project.pk,
    'project_name': self.project.name,
    'version_id': self.version.pk,
    'version_name': self.version.name,
    'library_type': '执行库',
}, {
    'project_id': self.project.pk,
    'project_name': self.project.name,
    'version_id': baseline_version.pk,
    'version_name': baseline_version.name,
    'library_type': '基线库',
}])
```

- [x] **Step 2: Run it and verify RED**

Run `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_semantic_execution_scope_uses_candidate_selection_for_assignee_summary -v 2`.

Expected: failure because the current direct clarification creates `execution_scope_options` instead of a planner payload.

- [x] **Step 3: Route only bounded semantic cases to the planner**

Import `semantic_execution_scope_candidates`. After the exact/context resolver returns `None`, calculate candidate rows only for `_is_execution_scope_question(normalized_question)` and only from the current question. The candidate helper returns an empty list when the user provided a project without a version reference. Update `_direct_plan()` so it returns the scope table only when no semantic candidates exist:

```python
def _direct_plan(normalized_question, normalized_focus, execution_scope=None,
                 semantic_scope_candidates=()):
    if _needs_execution_scope_clarification(
        normalized_question, normalized_focus, execution_scope=execution_scope,
    ) and not semantic_scope_candidates:
        return {'calls': [{'tool': 'execution_scope_options', 'arguments': {}}]}
```

Add `execution_scope_candidates` to `planner_payload`, include a deterministic JSON representation in `_plan_cache_key()`, and update `PLANNER_SYSTEM_PROMPT`: candidate-path plans select exactly one candidate, never use `execution_scope_options`, and use `group_by: "assignee"` for “分给谁”, executors, or assignees. Do not change `backend/ai_skills/execution-scope-clarification/SKILL.md`.

- [x] **Step 4: Verify the semantic and unscoped paths**

Run `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_semantic_execution_scope_uses_candidate_selection_for_assignee_summary ai_assistant.tests.AiAssistantServiceTests.test_unscoped_weekly_execution_question_uses_the_scope_table_constraint -v 2`.

Expected: semantic request uses planner then answer; `本周执行情况` remains the existing scope-table response.

### Task 3: Enforce the candidate boundary server-side

**Files:**

- Modify: `backend/ai_assistant/tests.py:3056-3077`
- Modify: `backend/ai_assistant/assistant_service.py:630-752`

- [x] **Step 1: Write failing invalid-plan tests**

Add two tests against the semantic scenario. One planner response calls `execution_scope_options`; another uses the right project but an unlisted version. Each expects `AiAssistantPlanError` and exactly one provider call:

```python
with self.assertRaises(AiAssistantPlanError):
    resolve_plan(self.member, config, question, None)
post.assert_called_once()
```

- [x] **Step 2: Run them and verify RED**

Run `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_semantic_execution_scope_rejects_scope_options ai_assistant.tests.AiAssistantServiceTests.test_semantic_execution_scope_rejects_candidate_outside_selection -v 2`.

Expected: at least one test fails because candidate selections are not currently validated.

- [x] **Step 3: Add strict candidate-plan validation**

Add a validator called after `_validate_named_execution_scope_plan()`:

```python
def _validate_semantic_execution_scope_plan(plan, candidates):
    if not candidates:
        return
    allowed_pairs = {
        (candidate['project_id'], candidate['version_id'])
        for candidate in candidates
    }
    scoped_tools = {'search_test_cases', 'execution_summary', 'version_case_counts'}
    selected_pairs = set()
    for call in plan['calls']:
        if call['tool'] == 'execution_scope_options':
            raise AiAssistantPlanError('Semantic execution scope cannot request options.')
        if call['tool'] in scoped_tools:
            pair = (call['arguments'].get('project_id'), call['arguments'].get('version_id'))
            if pair not in allowed_pairs:
                raise AiAssistantPlanError('Semantic execution scope must use a candidate pair.')
            selected_pairs.add(pair)
    if len(selected_pairs) != 1:
        raise AiAssistantPlanError('Semantic execution scope must select one candidate pair.')
```

No query may run without a selected candidate pair; model IDs cannot expand access.

- [x] **Step 4: Verify invalid plans and full backend scope**

Run both targeted validation tests, then `python manage.py test ai_assistant -v 1`.

Expected: targeted tests and the full suite finish with zero failures.

### Task 4: Review and commit

**Files:**

- Modify: `docs/superpowers/plans/2026-09-10-semantic-execution-scope-implementation.md` — mark completed steps and record verification.

- [x] **Step 1: Inspect the focused diff**

Run `git diff --check` and `git diff -- backend/ai_assistant/assistant_tools.py backend/ai_assistant/assistant_service.py backend/ai_assistant/tests.py`.

Expected: no whitespace errors and no modification to the administrator-managed skill file.

- [x] **Step 2: Commit the tested implementation**

Run:

```powershell
git add backend/ai_assistant/assistant_tools.py backend/ai_assistant/assistant_service.py backend/ai_assistant/tests.py docs/superpowers/plans/2026-09-10-semantic-execution-scope-implementation.md
git commit -m "fix: select execution scope semantically"
```

Expected: one feature commit with implementation, regression tests, and plan only.

## Execution record

- 2026-09-10: Targeted candidate, semantic-route, rejection, and unscoped-clarification tests passed.
- 2026-09-10: `python manage.py test ai_assistant -v 1` passed: 183 tests, 0 failures.

# External Test Case API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the approved project/library/version-scoped external read-only sync API, including service keys, complete case data, current-assignee statistics, and reliable incremental changes.

**Architecture:** A separate Django `external_api` app owns credentials, request handling, serialization, pagination, and change events. Existing internal write APIs remain unchanged externally; model signals and explicit hooks for bulk writes publish events. Each sync cursor is signed and bound to a key and scope.

**Tech Stack:** Django 6, Django REST Framework, SQLite-compatible Django ORM, drf-spectacular, Django test runner.

---

### Task 1: External credential and security foundation

**Files:** Create `backend/external_api/{__init__,apps,models,authentication,permissions,admin,tests}.py`, migrations; modify `backend/config/settings.py` and `backend/config/urls.py`.

- [ ] Write a failing API test: `GET /api/external/v1/projects` without a key returns `401` and a JWT is not accepted; a created service key lists only authorized project IDs.
- [ ] Run `python backend/manage.py test external_api.tests.ExternalAuthTests -v 2`; expect failures for missing app/routes.
- [ ] Add `ExternalAPIKey` with SHA-256 hash, unique prefix, active flag, expiry, M2M project whitelist, creator and last-use time. Generate 256-bit random tokens; expose plaintext only on create/rotate. Add admin-only internal create/list/deactivate/rotate routes and tests.
- [ ] Add independent authentication, project authorization, fixed-window 60/minute rate limit, request ID, no-store header, and sanitized audit records. Return uniform `error.code` JSON for 400/401/403/404/405/429.
- [ ] Run the focused security tests, then `python backend/manage.py test projects testcases external_api -v 1`.
- [ ] Commit the security foundation when verified.

### Task 2: Scoped read model and reports

**Files:** Create `backend/external_api/{serializers,pagination,views,urls}.py`; extend `backend/external_api/tests.py`.

- [ ] Write failing tests for project/type/version discovery; project/library/version mismatch; complete, non-truncated case fields without attachment metadata; comment/log lists; unversioned scope; statistics; assignee summaries and pending/completed filters.
- [ ] Run the focused tests and confirm expected route/field failures.
- [ ] Implement only GET endpoints from the approved specification using scope-resolving helpers. Bind all queryset filters to an authorized project and an exact version or unversioned scope. Use stable ID cursor pages of at most 100 records.
- [ ] Reject unknown and incompatible query parameters; verify `case_id` and `testcase_id` cannot escape scope. Serialize users as `{id, display_name}` and UTC ISO-8601 times.
- [ ] Run focused and existing tests; commit verified read endpoints.

### Task 3: Complete and incremental sync

**Files:** Create `backend/external_api/{change_events,sync}.py`; add `ExternalChangeEvent` migration; modify `backend/testcases/apps.py`, `backend/config/settings.py`, and bulk-write actions in `backend/testcases/views.py`; extend tests.

- [ ] Write failing tests for initial full pagination, final sync cursor, incremental upsert/delete, comment edit/delete, case move, restore, bulk update/create/delete, cursor scope/key mismatch, expiration, and retry idempotence.
- [ ] Run the focused tests and verify they fail for missing sync behavior.
- [ ] Capture individual saves/deletes with signals and bulk writes with explicit hooks, transactionally. Record event payloads so deleted or moved objects remain representable.
- [ ] Implement signed cursor state with a captured change-event high-water mark. Full sync pages cases/comments/logs in ID order; incremental sync pages event IDs through a captured high-water mark; return `410` for expired cursors.
- [ ] Run focused/full tests and commit verified sync implementation.

### Task 4: Documentation and final verification

**Files:** Create `docs/external-testcase-api.md`; update external schema routes/configuration and tests.

- [ ] Write a failing schema smoke test for the independent external OpenAPI URL.
- [ ] Publish authenticated discovery, pagination, sync, empty/error examples, and the explicit distinction between current assignee and actual executor.
- [ ] Run `python backend/manage.py makemigrations --check --dry-run`, `python backend/manage.py check`, `python backend/manage.py test`, and a final `git diff --check`; inspect every result.
- [ ] Commit the finished implementation; do not push or alter the main checkout without an explicit integration decision.

# AI Chat Table Scroll Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve readable column widths for Markdown tables in the AI floating chat widget and provide horizontal scrolling only when a table exceeds the reply-card width.

**Architecture:** Keep the existing safe Markdown renderer and DOMPurify allowlist unchanged. Change only the assistant-message content overflow boundary and table/cell CSS in `AiChatWidget.vue`; update the source-level frontend test that guards the Markdown table contract.

**Tech Stack:** Vue 3 single-file components, scoped CSS, Node built-in test runner, Vite.

---

## File structure

- Modify: `frontend/src/components/AiChatWidget.vue:477-540` — make assistant Markdown content horizontally scrollable and use intrinsic table sizing.
- Modify: `frontend/test/aiChatWidget.test.js:115-128` — replace fixed-layout assertions with the no-compression / horizontal-scroll contract.

### Task 1: Lock in the no-compression table contract

**Files:**

- Modify: `frontend/test/aiChatWidget.test.js:115-128`

- [x] **Step 1: Write the failing regression test**

Replace the current fixed-table expectations with the desired style contract:

```js
test('keeps wide Markdown tables readable with horizontal scrolling', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const assistantContentStyles = source.match(
    /\.chat-message--assistant \.chat-message-content\s*\{[\s\S]*?\n\}/,
  )?.[0] || ''
  const tableStyles = source.match(
    /\.chat-message-content :deep\(table\)\s*\{[\s\S]*?\n\}/,
  )?.[0] || ''
  const cellStyles = source.match(
    /\.chat-message-content :deep\(th\),[\s\S]*?\n\}/,
  )?.[0] || ''

  assert.match(assistantContentStyles, /overflow-x:\s*auto/)
  assert.match(tableStyles, /display:\s*table/)
  assert.match(tableStyles, /width:\s*max-content/)
  assert.match(tableStyles, /min-width:\s*100%/)
  assert.match(tableStyles, /table-layout:\s*auto/)
  assert.match(cellStyles, /white-space:\s*nowrap/)
  assert.match(cellStyles, /overflow-wrap:\s*normal/)
  assert.doesNotMatch(tableStyles, /max-width:/)
  assert.doesNotMatch(tableStyles, /table-layout:\s*fixed/)
  assert.doesNotMatch(cellStyles, /overflow-wrap:\s*anywhere/)
})
```

- [x] **Step 2: Run the focused test and verify RED**

Run:

```powershell
node --test test/aiChatWidget.test.js
```

from `frontend/`.

Expected: the table-contract test fails because the component still uses `max-width: 100%`, `table-layout: fixed`, normal whitespace, and `overflow-wrap: anywhere`.

### Task 2: Apply the bounded horizontal-scroll layout

**Files:**

- Modify: `frontend/src/components/AiChatWidget.vue:477-540`

- [x] **Step 1: Apply the minimal assistant-content overflow style**

Extend the existing assistant-only message-content selector without changing the user-message selector:

```css
.chat-message--assistant .chat-message-content {
  max-width: 100%;
  overflow-x: auto;
  white-space: normal;
}
```

This constrains horizontal scrolling to assistant reply content while leaving the chat message list, basis, sources, and composer unaffected.

- [x] **Step 2: Replace fixed table compression with intrinsic sizing**

Use these table and cell declarations:

```css
.chat-message-content :deep(table) {
  display: table;
  width: max-content;
  min-width: 100%;
  margin: 0 0 4px;
  table-layout: auto;
  border-collapse: collapse;
}

.chat-message-content :deep(th),
.chat-message-content :deep(td) {
  padding: 4px 6px;
  border: 1px solid #dbe4ee;
  white-space: nowrap;
  overflow-wrap: normal;
}
```

Do not add HTML wrappers or modify `renderAiAssistantMarkdown.js`; the existing assistant-content element is the overflow boundary and the renderer remains safe and unchanged.

- [x] **Step 3: Run the focused test and verify GREEN**

Run:

```powershell
node --test test/aiChatWidget.test.js
```

from `frontend/`.

Expected: every widget test passes, including the new no-compression table regression.

### Task 3: Verify the frontend bundle and commit

**Files:**

- Modify: `docs/superpowers/plans/2026-09-10-ai-chat-table-scroll-implementation.md` — record actual verification results and completed steps.

- [x] **Step 1: Run full frontend test discovery**

Run:

```powershell
node --test test/*.test.js
```

from `frontend/`.

Expected: all frontend tests pass with no failure.

- [x] **Step 2: Build the production frontend**

Run:

```powershell
npm run build
```

from `frontend/`.

Expected: Vite emits a production bundle successfully.

- [x] **Step 3: Inspect and commit only this visual fix**

Run:

```powershell
git diff --check
git add frontend/src/components/AiChatWidget.vue frontend/test/aiChatWidget.test.js docs/superpowers/plans/2026-09-10-ai-chat-table-scroll-implementation.md
git commit -m "fix: scroll wide AI markdown tables"
```

Expected: the commit contains only the table scrolling styles, test, and implementation plan.

## Execution record

- 2026-09-10: The new table-layout regression failed before the CSS change and passed afterward.
- 2026-09-10: `node --test test/*.test.js` passed: 110 tests, 0 failures.
- 2026-09-10: `npm run build` completed successfully with Vite.

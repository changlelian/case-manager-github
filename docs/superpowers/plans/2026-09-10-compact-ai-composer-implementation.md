# Compact AI Composer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce the AI assistant composer to a single 40px input row with a matching 40×40px send button.

**Architecture:** Keep the existing Element Plus textarea, keyboard handler, disabled state, and composer layout. Change only the textarea row count and shared send-button dimensions so the control remains compact and aligned without changing chat behavior.

**Tech Stack:** Vue 3, Element Plus, Node built-in test runner, Vite.

---

### Task 1: Define the compact composer regression

**Files:**
- Modify: `frontend/test/aiChatWidget.test.js:166-180`
- Test: `frontend/test/aiChatWidget.test.js`

- [x] **Step 1: Replace the outdated 52px regression with the 40px requirement**

Replace the existing composer-sizing test with:

```javascript
test('keeps the one-row composer aligned with a 40px send button', () => {
  const source = readFileSync(widgetPath, 'utf8')
  const sharedButtonStyles = source.match(/\.chat-composer \.el-button\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(source, /:rows="1"/)
  assert.match(sharedButtonStyles, /flex:\s*0 0 40px/)
  assert.match(sharedButtonStyles, /width:\s*40px/)
  assert.match(sharedButtonStyles, /height:\s*40px/)
  assert.match(sharedButtonStyles, /min-width:\s*40px/)
  assert.match(sharedButtonStyles, /padding:\s*0/)
})
```

- [x] **Step 2: Run the widget test and verify it fails**

Run:

```powershell
cd frontend
node --test test/aiChatWidget.test.js
```

Expected: the compact composer test fails because the component still uses `:rows="2"` and 52px button dimensions.

### Task 2: Implement the compact controls

**Files:**
- Modify: `frontend/src/components/AiChatWidget.vue:110-130`
- Modify: `frontend/src/components/AiChatWidget.vue:679-689`
- Test: `frontend/test/aiChatWidget.test.js`

- [x] **Step 1: Change the input to one visible row**

Change the textarea prop to:

```vue
:rows="1"
```

Keep `type="textarea"`, `resize="none"`, `@keydown="handleKeydown"`, and the existing disabled binding unchanged so long input remains internally scrollable and keyboard submission behavior is preserved.

- [x] **Step 2: Change the shared send-button dimensions**

Update the `.chat-composer .el-button` rule to:

```css
.chat-composer .el-button {
  flex: 0 0 40px;
  width: 40px;
  min-width: 40px;
  height: 40px;
  padding: 0;
}
```

- [x] **Step 3: Run the widget test and verify it passes**

Run:

```powershell
cd frontend
node --test test/aiChatWidget.test.js
```

Expected: all widget tests pass, including the 40px composer regression.

- [x] **Step 4: Run the production build**

Run:

```powershell
cd frontend
npm run build
```

Expected: Vite exits with code 0.

- [x] **Step 5: Commit the implementation and tests**

```powershell
git add frontend/src/components/AiChatWidget.vue frontend/test/aiChatWidget.test.js
git commit -m "fix: compact AI chat composer controls"
```

### Task 3: Verify and record the integrated change

**Files:**
- Verify: `frontend/src/components/AiChatWidget.vue`
- Verify: `frontend/test/aiChatWidget.test.js`

- [x] **Step 1: Inspect the branch diff for whitespace errors**

Run:

```powershell
git diff main...HEAD --check
git status --short
```

Expected: no whitespace errors and no unstaged implementation files.

- [x] **Step 2: Mark this plan complete and commit it**

```powershell
git add docs/superpowers/plans/2026-09-10-compact-ai-composer-implementation.md
git commit -m "docs: record compact AI composer implementation"
```

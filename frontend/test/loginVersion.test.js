import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const loginPath = fileURLToPath(new URL('../src/views/Login.vue', import.meta.url))

test('shows the current v3.0.0 version on the login page', () => {
  const loginSource = readFileSync(loginPath, 'utf8')

  assert.match(loginSource, /class="login-version">版本 v3\.0\.0<\/span>/)
})

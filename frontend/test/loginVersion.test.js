import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const loginPath = fileURLToPath(new URL('../src/views/Login.vue', import.meta.url))

test('shows the current v3.1.0 version on the login page', () => {
  const loginSource = readFileSync(loginPath, 'utf8')

  assert.match(loginSource, /class="login-version">版本 v3\.1\.0<\/span>/)
})

test('keeps the frontend package and lockfile at v3.1.0', () => {
  const packagePath = fileURLToPath(new URL('../package.json', import.meta.url))
  const lockPath = fileURLToPath(new URL('../package-lock.json', import.meta.url))
  const manifest = JSON.parse(readFileSync(packagePath, 'utf8'))
  const lockfile = JSON.parse(readFileSync(lockPath, 'utf8'))

  assert.equal(manifest.version, '3.1.0')
  assert.equal(lockfile.version, '3.1.0')
  assert.equal(lockfile.packages[''].version, '3.1.0')
})

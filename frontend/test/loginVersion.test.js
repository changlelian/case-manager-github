import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const loginPath = fileURLToPath(new URL('../src/views/Login.vue', import.meta.url))

test('shows the package version on the login page', () => {
  const loginSource = readFileSync(loginPath, 'utf8')

  assert.match(loginSource, /import \{ version as appVersion \} from '\.\.\/\.\.\/package\.json'/)
  assert.match(loginSource, /class="login-version">版本 v\{\{ appVersion \}\}<\/span>/)
})

test('keeps the frontend package and lockfile versions in sync', () => {
  const packagePath = fileURLToPath(new URL('../package.json', import.meta.url))
  const lockPath = fileURLToPath(new URL('../package-lock.json', import.meta.url))
  const manifest = JSON.parse(readFileSync(packagePath, 'utf8'))
  const lockfile = JSON.parse(readFileSync(lockPath, 'utf8'))

  assert.match(manifest.version, /^\d+\.\d+\.\d+$/)
  assert.equal(lockfile.version, manifest.version)
  assert.equal(lockfile.packages[''].version, manifest.version)
})

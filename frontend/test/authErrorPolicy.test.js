import assert from 'node:assert/strict'
import test from 'node:test'

import { shouldHandleUnauthorizedResponse } from '../src/api/authErrorPolicy.js'

test('skips the session-expired handler for login failures', () => {
  const error = {
    config: { skipAuthExpiredHandler: true },
    response: { status: 401 },
  }

  assert.equal(shouldHandleUnauthorizedResponse(error), false)
})

test('keeps the session-expired handler for protected API failures', () => {
  const error = {
    config: {},
    response: { status: 401 },
  }

  assert.equal(shouldHandleUnauthorizedResponse(error), true)
})

test('central unauthorized handler retains single-session cleanup and redirect behavior', async () => {
  const { handleUnauthorizedResponse } = await import('../src/api/index.js')
  const removed = []
  const notices = []
  let scheduled
  let redirected = ''

  assert.equal(handleUnauthorizedResponse(
    { config: {}, response: { status: 401, data: { code: 'token_not_valid_single_session', detail: 'SECRET' } } },
    {
      storage: { removeItem: (key) => removed.push(key) },
      notify: (message) => notices.push(message),
      schedule: (callback, delay) => { scheduled = { callback, delay } },
      getPathname: () => '/projects',
      redirectToLogin: () => { redirected = '/login' },
    },
  ), true)

  assert.deepEqual(removed, ['token', 'user_role', 'user_id'])
  assert.deepEqual(notices, ['您已在别处登录，当前会话已失效'])
  assert.equal(scheduled.delay, 1500)
  scheduled.callback()
  assert.equal(redirected, '/login')
})

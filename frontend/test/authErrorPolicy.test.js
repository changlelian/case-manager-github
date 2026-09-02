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

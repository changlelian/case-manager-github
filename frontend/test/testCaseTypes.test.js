import assert from 'node:assert/strict'
import test from 'node:test'

import { testCaseTypeOptions } from '../src/composables/testCaseTypes.js'

test('provides every supported case type for shared form and batch-update controls', () => {
  assert.deepEqual(
    testCaseTypeOptions.map(option => option.value),
    ['functional', 'performance', 'compatibility', 'usability', 'api', 'automation', 'ui'],
  )
})

import assert from 'node:assert/strict'
import test from 'node:test'

import { getVersionLibraryLabel, getVersionLibraryTagType } from '../src/composables/versionLibraryLabels.js'

test('uses the current library names regardless of an API display label', () => {
  assert.equal(getVersionLibraryLabel('case_library'), '基线库')
  assert.equal(getVersionLibraryLabel('dev_library'), '执行库')
  assert.equal(getVersionLibraryTagType('case_library'), 'success')
  assert.equal(getVersionLibraryTagType('dev_library'), 'primary')
})

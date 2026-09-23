import assert from 'node:assert/strict'
import test from 'node:test'

import { caseTypeOptions, defaultCaseType } from '../src/composables/testCaseTypes.js'

test('builds options from one project and keeps a disabled historical value visible', () => {
  const types = [
    { code: 'functional', name: '功能测试', is_enabled: true, is_default: false },
    { code: 'smoke', name: '冒烟测试', is_enabled: true, is_default: true },
    { code: 'old', name: '旧类型', is_enabled: false, is_default: false },
  ]
  assert.deepEqual(
    caseTypeOptions(types).map(option => option.value),
    ['functional', 'smoke'],
  )
  assert.deepEqual(caseTypeOptions(types, { includeDisabledCode: 'old' })[2], {
    label: '旧类型（已停用）', value: 'old', disabled: true,
  })
  assert.equal(defaultCaseType(types), 'smoke')
})

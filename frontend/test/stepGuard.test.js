import test from 'node:test'
import assert from 'node:assert/strict'
import * as rules from '../src/views/automation/skillRules.js'

test('explicit recovery permissions require Midscene without overriding step verification', () => {
  assert.equal(rules.verificationMode({ failure_recovery: 'inherit' }), 'auto')
  for (const failure_recovery of ['preserve', 'cancel_empty']) {
    assert.equal(rules.verificationMode({ failure_recovery }), 'final')
    assert.equal(rules.verificationMode({ failure_recovery, verification: 'step' }), 'step')
    assert.ok(rules.recoveryLabels[failure_recovery])
  }
})

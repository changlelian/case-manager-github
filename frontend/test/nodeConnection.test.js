import test from 'node:test'
import assert from 'node:assert/strict'
import { canAccessRoute, executionNodeAccess } from '../src/router/permissions.js'
import { commandOptions, isHeartbeatCommand, nodeVersion, runnerDownloadLabel } from '../src/views/automation/nodeConnection.js'

test('download buttons show each server bundle version separately from the last heartbeat', () => {
  assert.equal(nodeVersion({ agent_version: 'automation-runner/1.31.0/midscene-desktop' }), 'v1.31.0')
  assert.equal(runnerDownloadLabel('windows', '1.35.0'), '下载 Windows v1.35.0')
  assert.equal(runnerDownloadLabel('linux', '1.34.1'), '下载 Linux v1.34.1')
  assert.equal(runnerDownloadLabel('windows', null), '下载 Windows 版')
  assert.equal(runnerDownloadLabel('linux'), '下载 Linux 版')
})

test('execution node management is available to administrators, test managers and testers', () => {
  for (const role of ['admin', 'manager', 'tester', 'member', null]) {
    assert.equal(canAccessRoute(executionNodeAccess, role), ['admin', 'manager', 'tester'].includes(role))
  }
})

test('runner versions use the same three-part format for current and legacy heartbeats', () => {
  for (const [agent_version, expected] of [
    ['automation-runner/1.29.0/midscene-desktop', 'v1.29.0'],
    ['automation-runner/1.21.2/midscene-android', 'v1.21.2'],
    ['automation-runner/1.28/simulator', 'v1.28.0'],
    ['automation-runner/1.9/midscene-desktop', 'v1.9.0'],
    ['automation-runner/unknown', '未识别'],
  ]) {
    assert.equal(nodeVersion({ agent_version }), expected)
  }
})

test('a missing report is distinct from a heartbeat without an executor version', () => {
  const node = { platform: 'windows', agent_version: '' }
  assert.equal(nodeVersion(node), '未上报')
  node.last_seen_at = '2026-12-01T00:00:00Z'
  assert.equal(nodeVersion(node), '仅心跳')
  assert.equal(nodeVersion({ ...node, windows_launch: {} }), '未上报')
  assert.equal(nodeVersion({ ...node, platform: 'android' }), '未上报')
})

test('the target platform and launch configuration select the available host terminals', () => {
  for (const [node, heartbeat, shells] of [
    [{ platform: 'windows', windows_launch: {} }, false, ['powershell']],
    [{ platform: 'windows' }, true, ['powershell']],
    [{ platform: 'linux' }, true, ['bash']],
    [{ platform: 'android' }, false, ['powershell', 'bash']],
  ]) {
    assert.equal(isHeartbeatCommand(node), heartbeat)
    assert.deepEqual(commandOptions(node).map(option => option.shell), shells)
  }
})

import assert from 'node:assert/strict'
import test from 'node:test'
import { skillDraft, skillTemplate } from '../src/views/automation/skillRules.js'

test('platform drafts have their own Markdown template and cannot inherit the current project or device', () => {
  const editor = {
    kind: 'platform', name: ' 通用规则 ', body: ' 规则正文 ', library: 'dev_library',
    software_version: 'v1', module: '编辑', rules: { require_data: true, reuse_sensor_ip: '192.0.2.1' },
  }
  assert.match(skillTemplate('platform'), /通用执行规则/)
  assert.deepEqual(skillDraft(editor, 5), {
    kind: 'platform', name: '通用规则', body: '规则正文', rules: { require_data: true },
    project: null, library: '', software_version: '', module: '',
  })
  const overview = skillDraft({ ...editor, kind: 'overview' }, 5)
  assert.equal(overview.project, 5)
  assert.equal(overview.software_version, 'v1')
  assert.equal(overview.rules.reuse_sensor_ip, '192.0.2.1')
  assert.equal(overview.module, '')
  assert.equal(skillDraft({ ...editor, kind: 'module' }, 5).module, '编辑')
})

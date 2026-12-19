import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { sensorMode, skillDraft, skillTemplate, verificationMode } from '../src/views/automation/skillRules.js'

test('application skills lock the library to execution while keeping project and version selectable', () => {
  const page = readFileSync(new URL('../src/views/automation/ApplicationSkillList.vue', import.meta.url), 'utf8')
  assert.match(page, /const executionLibrary = 'dev_library'/)
  assert.match(page, /<el-select :model-value="executionLibrary" aria-label="用例库" disabled>/)
  assert.match(page, /<el-select [^>]*aria-label="技能用例库" disabled>/)
  assert.doesNotMatch(page, /v-model="(?:editor\.)?library"|library\.value\s*=/)
  assert.match(page, /v-model="projectId"[^>]*@change="changeProject"/)
  assert.match(page, /v-model="softwareVersion"/)
  assert.match(page, /<SkillPrecheck [^>]*:library="executionLibrary"/)
  assert.match(page, /category: executionLibrary/)
  assert.match(page, /library: skill\?\.library \?\? executionLibrary/)
})

test('only an overview can grant Skill preparation, with or without a target', () => {
  const editor = { kind: 'overview', name: '应用', body: '仅使用测试设备', software_version: 'v1',
    sensorMode: 'skill', rules: {} }
  const draft = () => skillDraft(editor, 1).rules
  assert.equal(sensorMode({}), 'check')
  assert.equal(sensorMode({ prepare_sensor: true }), 'skill')
  assert.equal(sensorMode({ reuse_sensor_ip: '192.0.2.1' }), 'legacy')
  assert.equal(sensorMode(draft()), 'skill')
  assert.equal(verificationMode(draft()), 'final')
  assert.deepEqual(draft(), { preparation_mode: 'skill', reuse_sensor_ip: '' })
  editor.rules.reuse_sensor_ip = '192.0.2.2'
  assert.equal(draft().reuse_sensor_ip, '192.0.2.2')
  editor.sensorMode = 'check'
  assert.deepEqual(draft(), { preparation_mode: 'check', reuse_sensor_ip: '' })
  editor.rules.prepare_sensor = true
  editor.kind = 'module'
  assert.deepEqual(draft(), {})
})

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

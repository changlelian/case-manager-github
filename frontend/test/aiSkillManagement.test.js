import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const testDirectory = path.dirname(fileURLToPath(import.meta.url))
const frontendDirectory = path.resolve(testDirectory, '..')
const readSource = relativePath => fs.readFileSync(path.join(frontendDirectory, relativePath), 'utf8')

test('AI skill API client addresses the file-backed skill collection by slug', () => {
  const source = readSource('src/api/aiSkills.js')

  assert.match(source, /api\.get\('ai\/skills\/', \{ params \}\)/)
  assert.match(source, /api\.get\(`ai\/skills\/\$\{slug\}\//)
  assert.match(source, /api\.post\('ai\/skills\/', data\)/)
  assert.match(source, /api\.patch\(`ai\/skills\/\$\{slug\}\//)
  assert.match(source, /api\.delete\(`ai\/skills\/\$\{slug\}\//)
})

test('AI skill routes and system navigation are administrator-only', () => {
  const routerSource = readSource('src/router/index.js')
  const sidebarSource = readSource('src/components/Sidebar/index.vue')
  const layoutSource = readSource('src/components/Layout.vue')

  assert.match(routerSource, /path: 'settings\/ai-skills',[\s\S]*?name: 'AiSkillList',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-skills\/new',[\s\S]*?name: 'AiSkillCreate',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-skills\/:slug',[\s\S]*?name: 'AiSkillEdit',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(sidebarSource, /path: '\/settings\/ai-models'[\s\S]*?path: '\/settings\/ai-skills', title: 'AI 技能管理'/)
  assert.match(layoutSource, /'AiSkillList': 'AI 技能管理'/)
  assert.match(layoutSource, /'AiSkillCreate': '添加 AI 技能'/)
  assert.match(layoutSource, /'AiSkillEdit': '编辑 AI 技能'/)
})

test('AI skill list uses API records, Chinese labels, and warns that SKILL.md is deleted', () => {
  const source = readSource('src/views/system/AiSkillList.vue')

  assert.match(source, /getAiSkills\(/)
  assert.match(source, /deleteAiSkill\(row\.slug\)/)
  assert.match(source, /SKILL\.md/)
  assert.match(source, /scopeLabel/)
  assert.match(source, /updated_by/)
  assert.match(source, /priority/)
  assert.match(source, /enabled/)
  assert.match(source, /scope === 'global' \? '全局约束' : '场景规则'/)
  assert.match(source, /action === 'fixed_reply' \? '固定回复' : '附加约束'/)
  assert.match(source, /const isChineseMessage = value => typeof value === 'string' && \/\[\\u4e00-\\u9fff\]\/.test\(value\)/)
})

test('AI skill form enforces scope constraints and uses the existing sanitized markdown renderer', () => {
  const source = readSource('src/views/system/AiSkillForm.vue')

  assert.match(source, /renderAiAssistantMarkdown/)
  assert.match(source, /v-html="bodyPreview"/)
  assert.match(source, /form\.scope === 'global'/)
  assert.match(source, /form\.action = 'prompt_constraint'/)
  assert.match(source, /场景技能至少填写一个触发关键词或语义意图/)
  assert.match(source, /\^\[a-z0-9\]\+\(\?:-\[a-z0-9\]\+\)\*\$/)
  assert.match(source, /:disabled="!isCreateMode"/)
  assert.match(source, /form\.keywordsText = ''/)
  assert.match(source, /form\.keywords = \[\]/)
  assert.match(source, /form\.semantic_intent = ''/)
  assert.match(source, /keywords: isGlobal \? \[\] : form\.keywords/)
  assert.match(source, /semantic_intent: isGlobal \? '' : form\.semantic_intent\.trim\(\)/)
  assert.match(source, /AI Skill 已保存/)
  assert.match(source, /const isChineseMessage = value => typeof value === 'string' && \/\[\\u4e00-\\u9fff\]\/.test\(value\)/)
})

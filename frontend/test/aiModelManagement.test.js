import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const testDirectory = path.dirname(fileURLToPath(import.meta.url))
const frontendDirectory = path.resolve(testDirectory, '..')
const readSource = relativePath => fs.readFileSync(path.join(frontendDirectory, relativePath), 'utf8')

test('AI model API client targets the model management collection and current action', () => {
  const source = readSource('src/api/aiModels.js')

  assert.match(source, /api\.get\('ai\/models\/'/)
  assert.match(source, /api\.get\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.post\('ai\/models\/'/)
  assert.match(source, /api\.patch\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.delete\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.post\(`ai\/models\/\$\{id\}\/set-current\/`\)/)
  assert.doesNotMatch(source, /localStorage\.setItem\([^\n]*api_key/)
})

test('AI model management routes and navigation are administrator-only', () => {
  const routerSource = readSource('src/router/index.js')
  const layoutSource = readSource('src/components/Layout.vue')

  assert.match(routerSource, /path: 'settings\/ai-models',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-models\/new',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-models\/:id',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(layoutSource, /<el-menu-item index="\/settings\/ai-models">[\s\S]*?AI 模型管理/)
  assert.match(layoutSource, /<template v-if="isAdmin">[\s\S]*?AI 模型管理/)
})

test('model list renders only API records and protects disabled current-model action', () => {
  const source = readSource('src/views/system/AiModelList.vue')

  assert.match(source, /getAiModels\(/)
  assert.match(source, /modelConfigs\.value = Array\.isArray\(response\) \? response : \(response\.results \|\| \[\]\)/)
  assert.doesNotMatch(source, /modelConfigs\s*=\s*ref\(\s*\[\s*\{/)
  assert.match(source, /:disabled="!scope\.row\.is_enabled"/)
  assert.match(source, /setCurrentAiModel\(row\.id\)/)
  assert.match(source, /deleteAiModel\(row\.id\)/)
})

test('model form never pre-fills API keys and requires them for new configurations', () => {
  const source = readSource('src/views/system/AiModelForm.vue')

  assert.match(source, /api_key:\s*''/)
  assert.match(source, /required: isCreateMode\.value/)
  assert.match(source, /type="password"/)
  assert.match(source, /留空保留已配置密钥/)
  assert.match(source, /api_key_configured/)
  assert.doesNotMatch(source, /form\.api_key\s*=\s*config\.api_key/)
})

test('model form warns about re-entering a key after endpoint changes', () => {
  const source = readSource('src/views/system/AiModelForm.vue')

  assert.match(source, /服务地址已变更，请重新输入 API Key/)
  assert.match(source, /form\.base_url\s*!==\s*originalBaseUrl\.value/)
})

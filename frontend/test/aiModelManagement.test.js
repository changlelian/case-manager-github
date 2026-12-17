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

  assert.match(source, /api\.get\('ai\/models\/', \{ params \}\)/)
  assert.match(source, /api\.get\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.post\('ai\/models\/'/)
  assert.match(source, /api\.patch\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.delete\(`ai\/models\/\$\{id\}\//)
  assert.match(source, /api\.post\(`ai\/models\/\$\{id\}\/set-current\/`\)/)
  assert.doesNotMatch(source, /localStorage\.setItem\([^\n]*api_key/)
})

test('model pagination reads paginated responses and preserves array-response compatibility', async () => {
  const { normalizeAiModelPage } = await import('../src/composables/aiModelPagination.js')

  assert.deepEqual(normalizeAiModelPage({
    count: 41,
    next: 'http://example.test/api/ai/models/?page=2',
    previous: null,
    results: [{ id: 1 }],
  }), {
    items: [{ id: 1 }],
    total: 41,
    isServerPaginated: true,
  })
  assert.deepEqual(normalizeAiModelPage([{ id: 1 }, { id: 2 }]), {
    items: [{ id: 1 }, { id: 2 }],
    total: 2,
    isServerPaginated: false,
  })
})

test('model pagination slices unpaginated array responses for every requested page', async () => {
  const { normalizeAiModelPage } = await import('../src/composables/aiModelPagination.js')
  const models = Array.from({ length: 41 }, (_, index) => ({ id: index + 1 }))

  assert.deepEqual(normalizeAiModelPage(models, { currentPage: 1, pageSize: 20 }), {
    items: models.slice(0, 20),
    total: 41,
    isServerPaginated: false,
  })
  assert.deepEqual(normalizeAiModelPage(models, { currentPage: 2, pageSize: 20 }), {
    items: models.slice(20, 40),
    total: 41,
    isServerPaginated: false,
  })
  assert.deepEqual(normalizeAiModelPage(models, { currentPage: 3, pageSize: 20 }), {
    items: models.slice(40, 60),
    total: 41,
    isServerPaginated: false,
  })
})

test('model pagination returns to the last valid page after a deletion', async () => {
  const { getPageAfterAiModelDeletion } = await import('../src/composables/aiModelPagination.js')

  assert.equal(getPageAfterAiModelDeletion({ currentPage: 3, pageSize: 20, total: 41 }), 2)
  assert.equal(getPageAfterAiModelDeletion({ currentPage: 2, pageSize: 20, total: 40 }), 2)
  assert.equal(getPageAfterAiModelDeletion({ currentPage: 1, pageSize: 20, total: 1 }), 1)
})

test('AI model management routes and navigation are administrator-only', () => {
  const routerSource = readSource('src/router/index.js')
  const sidebarSource = readSource('src/components/Sidebar/index.vue')

  assert.match(routerSource, /path: 'settings\/ai-models',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-models\/new',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(routerSource, /path: 'settings\/ai-models\/:id',[\s\S]*?meta: \{ requiresAdmin: true \}/)
  assert.match(sidebarSource, /path: '\/settings\/ai-models', title: 'AI 模型管理'/)
  assert.match(sidebarSource, /canAccessRoute\(router\.resolve\(item\.path\)\.meta, role\)/)
})

test('model list renders only API records and protects disabled current-model action', () => {
  const source = readSource('src/views/system/AiModelList.vue')

  assert.match(source, /getAiModels\(/)
  assert.match(source, /const page = normalizeAiModelPage\(response, \{ currentPage: currentPage\.value, pageSize: pageSize\.value \}\)/)
  assert.match(source, /modelConfigs\.value = page\.items/)
  assert.doesNotMatch(source, /modelConfigs\s*=\s*ref\(\s*\[\s*\{/)
  assert.match(source, /:disabled="!scope\.row\.is_enabled"/)
  assert.match(source, /setCurrentAiModel\(row\.id\)/)
  assert.match(source, /deleteAiModel\(row\.id\)/)
})

test('model list submits its current page and presents page controls', () => {
  const source = readSource('src/views/system/AiModelList.vue')

  assert.match(source, /getAiModels\(\{ page: currentPage\.value, page_size: pageSize\.value \}\)/)
  assert.match(source, /const total = ref\(0\)/)
  assert.match(source, /<el-pagination/)
  assert.match(source, /:total="total"/)
  assert.match(source, /@size-change="handleSizeChange"/)
  assert.match(source, /@current-change="handlePageChange"/)
  assert.match(source, /getPageAfterAiModelDeletion/)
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

test('model form saves separate deadlines and the task form shows the runner settings', () => {
  const form = readSource('src/views/system/AiModelForm.vue')
  assert.match(form, /v-model="form\.step_timeout_seconds"/)
  assert.match(form, /step_timeout_seconds: form\.step_timeout_seconds/)
  assert.match(form, /timeout_seconds: form\.timeout_seconds/)
  const taskForm = readSource('src/views/automation/AutomationTaskForm.vue')
  assert.match(taskForm, /setting\.model\.step_timeout_seconds/)
  assert.match(taskForm, /setting\.model\.midscene_defaults/)
})

test('execution log header shows the model name without model settings or plan details', () => {
  const drawer = readSource('src/views/automation/AutomationLogDrawer.vue')
  const header = drawer.slice(drawer.indexOf('class="report-meta"'), drawer.indexOf('<div v-loading="reportLoading"'))
  assert.match(header, /reportLocation/)
  assert.match(header, /<el-tag[^>]*>\{\{ report\.vision_model\.name \}\}/)
  assert.doesNotMatch(header, /timeout_seconds|midscene_defaults|\.family|device_name|plan_name|failure_strategy/)
})

test('model form warns about re-entering a key after endpoint changes', () => {
  const source = readSource('src/views/system/AiModelForm.vue')

  assert.match(source, /服务地址已变更，请重新输入 API Key/)
  assert.match(source, /form\.base_url\s*!==\s*originalBaseUrl\.value/)
})

test('model form prevents concurrent saves and shows one persistent error from the server', () => {
  const source = readSource('src/views/system/AiModelForm.vue')
  const submit = source.slice(source.indexOf('const handleSubmit ='))
  assert.match(submit, /if \([^)]*saving\.value\) return[\s\S]*saving\.value = true[\s\S]*await formRef\.value\.validate\(/)
  assert.match(submit, /finally\s*\{\s*saving\.value = false/)
  assert.match(submit, /saveError\.value = readErrorMessage\(error,/)
  assert.match(source, /<el-alert\s+v-if="saveError"[^>]*:title="saveError"/)
})

test('unreadable keys can be replaced from the existing model form', () => {
  const form = readSource('src/views/system/AiModelForm.vue')
  const list = readSource('src/views/system/AiModelList.vue')
  assert.match(list, /v-if="row\.api_key_configured === false"[^>]*>需补填 API Key/)
  assert.match(form, /原密钥无法读取，请重新填写 API Key/)
  assert.match(form, /isCreateMode\.value \|\| !apiKeyConfigured\.value/)
})

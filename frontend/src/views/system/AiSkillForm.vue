<template>
  <div class="ai-skill-form-page" v-loading="loading">
    <header class="page-header">
      <div>
        <h1>{{ isCreateMode ? '添加 AI 技能' : '编辑 AI 技能' }}</h1>
        <p>技能会保存为服务器上的 SKILL.md 文件，并在 AI 对话中按作用域匹配。</p>
      </div>
      <el-button :disabled="formDisabled" @click="goBack">返回列表</el-button>
    </header>

    <el-alert
      v-if="loadError"
      class="error-alert"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="form-card">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" :disabled="formDisabled" @submit.prevent>
        <div class="form-grid">
          <el-form-item label="名称" prop="name">
            <el-input v-model="form.name" maxlength="120" show-word-limit placeholder="例如：发布说明格式" />
          </el-form-item>
          <el-form-item label="Slug" prop="slug">
            <el-input
              v-model="form.slug"
              maxlength="80"
              :disabled="!isCreateMode"
              placeholder="例如：release-notes-format"
            />
            <div class="field-help">仅支持小写字母、数字和单个连字符；创建后不可修改。</div>
          </el-form-item>
        </div>

        <div class="form-grid">
          <el-form-item label="作用域" prop="scope">
            <el-radio-group v-model="form.scope">
              <el-radio value="global">全局约束</el-radio>
              <el-radio value="scenario">场景规则</el-radio>
            </el-radio-group>
            <div class="field-help">全局技能始终应用；场景技能仅在触发条件匹配时应用。</div>
          </el-form-item>
          <el-form-item label="优先级" prop="priority">
            <el-input-number v-model="form.priority" :min="0" :max="1000" controls-position="right" />
            <div class="field-help">数值越大，优先级越高（0–1000）。</div>
          </el-form-item>
        </div>

        <div class="form-grid">
          <el-form-item label="动作" prop="action">
            <el-radio-group v-model="form.action">
              <el-radio value="prompt_constraint">附加约束</el-radio>
              <el-radio v-if="form.scope === 'scenario'" value="fixed_reply">固定回复</el-radio>
            </el-radio-group>
            <div class="field-help">
              <template v-if="form.scope === 'global'">全局技能只能使用提示约束。</template>
              <template v-else>提示约束会补充给模型；固定回复会直接返回技能正文。</template>
            </div>
          </el-form-item>
          <el-form-item label="启用状态" prop="enabled">
            <el-switch v-model="form.enabled" active-text="启用" inactive-text="禁用" />
          </el-form-item>
        </div>

        <template v-if="form.scope === 'scenario'">
          <el-form-item label="触发关键词" prop="keywordsText">
            <el-input
              v-model="form.keywordsText"
              type="textarea"
              :rows="3"
              maxlength="1619"
              show-word-limit
              placeholder="每行一个关键词，例如：&#10;发布说明&#10;版本摘要"
            />
            <div class="field-help">最多 20 个关键词，每个不超过 80 个字符。</div>
          </el-form-item>
          <el-form-item label="语义意图" prop="semantic_intent">
            <el-input
              v-model="form.semantic_intent"
              type="textarea"
              :rows="3"
              maxlength="1000"
              show-word-limit
              placeholder="例如：用户希望生成精炼的版本发布说明。"
            />
            <div class="field-help">场景技能至少填写一个触发关键词或语义意图。</div>
          </el-form-item>
        </template>

        <el-form-item label="技能正文" prop="body">
          <el-input
            v-model="form.body"
            type="textarea"
            :rows="12"
            maxlength="12000"
            show-word-limit
            placeholder="请输入技能正文，支持 Markdown。"
          />
          <div class="field-help">正文支持 Markdown，保存前会作为 SKILL.md 的正文写入。</div>
        </el-form-item>

        <section class="preview-panel" aria-label="技能正文预览">
          <div class="preview-title">正文预览</div>
          <!-- renderAiAssistantMarkdown applies the existing DOMPurify-based allowlist before v-html renders. -->
          <div v-if="form.body.trim()" class="markdown-preview" v-html="bodyPreview" />
          <div v-else class="preview-empty">输入技能正文后将在这里预览。</div>
        </section>

        <div class="form-actions">
          <el-button :disabled="formDisabled" @click="goBack">取消</el-button>
          <el-button type="primary" :loading="saving" :disabled="loading" @click="handleSubmit">保存</el-button>
        </div>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createAiSkill, getAiSkill, updateAiSkill } from '@/api/aiSkills'
import { renderAiAssistantMarkdown } from '@/composables/renderAiAssistantMarkdown'

const route = useRoute()
const router = useRouter()
const formRef = ref()
const saving = ref(false)
const loading = ref(false)
const loadError = ref('')

const form = reactive({
  name: '',
  slug: '',
  scope: 'scenario',
  action: 'prompt_constraint',
  priority: 0,
  enabled: true,
  keywordsText: '',
  keywords: [],
  semantic_intent: '',
  body: '',
})

const isCreateMode = computed(() => !route.params.slug)
const formDisabled = computed(() => loading.value || saving.value)
const bodyPreview = computed(() => renderAiAssistantMarkdown(form.body))
const slugPattern = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

const parseKeywords = value => value.split(/\r?\n/).map(keyword => keyword.trim()).filter(Boolean)
const isChineseMessage = value => typeof value === 'string' && /[\u4e00-\u9fff]/.test(value)
const validateSlug = (rule, value, callback) => {
  if (!isCreateMode.value || slugPattern.test(value)) return callback()
  return callback(new Error('Slug 仅支持小写字母、数字和单个连字符。'))
}
const validateScenarioTriggers = (rule, value, callback) => {
  if (form.scope === 'global' || parseKeywords(form.keywordsText).length || form.semantic_intent.trim()) return callback()
  return callback(new Error('场景技能至少填写一个触发关键词或语义意图。'))
}

const rules = computed(() => ({
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  slug: [
    { required: true, message: '请输入 Slug', trigger: 'blur' },
    { validator: validateSlug, trigger: 'blur' },
  ],
  scope: [{ required: true, message: '请选择作用域', trigger: 'change' }],
  action: [{ required: true, message: '请选择动作', trigger: 'change' }],
  priority: [{ required: true, type: 'number', message: '请输入 0 到 1000 的优先级', trigger: 'change' }],
  keywordsText: [{ validator: validateScenarioTriggers, trigger: 'blur' }],
  semantic_intent: [{ validator: validateScenarioTriggers, trigger: 'blur' }],
  body: [{ required: true, message: '请输入技能正文', trigger: 'blur' }],
}))

const readErrorMessage = (error, fallback) => {
  const responseData = error?.response?.data
  if (isChineseMessage(responseData?.detail)) return responseData.detail
  if (isChineseMessage(responseData?.message)) return responseData.message
  if (isChineseMessage(responseData)) return responseData
  if (responseData && typeof responseData === 'object') {
    const message = Object.values(responseData).flat().find(isChineseMessage)
    if (message) return message
  }
  return fallback
}

const resetForm = () => {
  form.name = ''
  form.slug = ''
  form.scope = 'scenario'
  form.action = 'prompt_constraint'
  form.priority = 0
  form.enabled = true
  form.keywordsText = ''
  form.keywords = []
  form.semantic_intent = ''
  form.body = ''
}

const loadSkill = async () => {
  loadError.value = ''
  resetForm()
  if (isCreateMode.value) return

  loading.value = true
  try {
    const skill = await getAiSkill(route.params.slug)
    form.name = skill.name || ''
    form.slug = skill.slug || ''
    form.scope = skill.scope || 'scenario'
    form.action = skill.action || 'prompt_constraint'
    form.priority = Number.isInteger(skill.priority) ? skill.priority : 0
    form.enabled = Boolean(skill.enabled)
    form.keywords = Array.isArray(skill.keywords) ? skill.keywords : []
    form.keywordsText = form.keywords.join('\n')
    form.semantic_intent = skill.semantic_intent || ''
    form.body = skill.body || ''
  } catch (error) {
    loadError.value = readErrorMessage(error, '获取 AI 技能失败，请返回列表后重试。')
  } finally {
    loading.value = false
  }
}

const goBack = () => router.push({ name: 'AiSkillList' })

const handleSubmit = async () => {
  if (!formRef.value || formDisabled.value) return
  form.keywords = parseKeywords(form.keywordsText)
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  saving.value = true
  try {
    const isGlobal = form.scope === 'global'
    const payload = {
      name: form.name.trim(),
      slug: form.slug.trim(),
      scope: form.scope,
      action: form.action,
      priority: form.priority,
      enabled: form.enabled,
      keywords: isGlobal ? [] : form.keywords,
      semantic_intent: isGlobal ? '' : form.semantic_intent.trim(),
      body: form.body.trim(),
    }
    if (isCreateMode.value) {
      await createAiSkill(payload)
    } else {
      await updateAiSkill(route.params.slug, payload)
    }
    ElMessage.success('AI Skill 已保存')
    goBack()
  } catch (error) {
    ElMessage.error(readErrorMessage(error, '保存 AI 技能失败，请稍后重试。'))
  } finally {
    saving.value = false
  }
}

watch(() => form.scope, scope => {
  if (scope === 'global') {
    form.action = 'prompt_constraint'
    form.keywordsText = ''
    form.keywords = []
    form.semantic_intent = ''
  }
})
watch(() => route.params.slug, loadSkill)
onMounted(loadSkill)
</script>

<style scoped>
.ai-skill-form-page { max-width: 920px; margin: 0 auto; padding: 24px 0 32px; }
.page-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 20px; }
.page-header h1, .page-header p { margin: 0; }
.page-header h1 { color: #1f2d3d; font-size: 20px; font-weight: 600; }
.page-header p, .field-help { color: #667085; font-size: 12px; line-height: 1.5; }
.page-header p { margin-top: 4px; }
.error-alert { margin-bottom: 16px; }
.form-card { padding: 4px 8px; }
.form-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; }
.field-help { margin-top: 6px; }
.preview-panel { margin-top: 4px; border: 1px solid #dcdfe6; border-radius: 4px; overflow: hidden; }
.preview-title { padding: 10px 14px; color: #303133; font-size: 14px; font-weight: 600; background: #f5f7fa; border-bottom: 1px solid #dcdfe6; }
.markdown-preview, .preview-empty { min-height: 100px; padding: 14px; color: #303133; line-height: 1.65; }
.preview-empty { color: #909399; }
.markdown-preview :deep(pre) { padding: 12px; overflow-x: auto; border-radius: 4px; background: #f5f7fa; }
.markdown-preview :deep(table) { width: 100%; border-collapse: collapse; }
.markdown-preview :deep(th), .markdown-preview :deep(td) { padding: 6px 8px; border: 1px solid #dcdfe6; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
@media (max-width: 767px) { .ai-skill-form-page { padding-top: 18px; } .page-header { flex-direction: column; } .form-grid { grid-template-columns: 1fr; gap: 0; } }
</style>

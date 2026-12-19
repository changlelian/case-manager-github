<template>
  <div class="ai-model-form-page">
    <header class="page-header">
      <div>
        <h1>{{ isCreateMode ? '添加 AI 模型' : '编辑 AI 模型' }}</h1>
        <p>填写 OpenAI 兼容服务的连接信息。API Key 只会安全提交，不会在页面中回显。</p>
      </div>
      <el-button @click="goBack">返回列表</el-button>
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
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent>
        <el-form-item label="显示名称" prop="name">
          <el-input v-model="form.name" maxlength="100" show-word-limit placeholder="例如：生产环境 GPT-4.1" />
        </el-form-item>

        <el-form-item label="服务地址" prop="base_url">
          <el-input v-model="form.base_url" placeholder="https://api.example.com/v1" />
          <div class="field-help">填写 OpenAI 兼容接口的 Base URL。</div>
        </el-form-item>

        <el-alert
          v-if="shouldRequireNewKey"
          class="endpoint-alert"
          type="warning"
          title="服务地址已变更，请重新输入 API Key。"
          :closable="false"
          show-icon
        />

        <el-form-item label="模型标识" prop="model_identifier">
          <el-input v-model="form.model_identifier" maxlength="200" placeholder="例如：qwen3.8-flash" />
        </el-form-item>

        <el-form-item label="Midscene 模型类型" prop="midscene_family">
          <el-select v-model="form.midscene_family" :empty-values="[null, undefined]" placeholder="自动识别">
            <el-option label="自动识别" value="" />
            <el-option v-for="family in families" :key="family" :label="family" :value="family" />
          </el-select>
          <div class="field-help">Windows 和 Android 自动化需要支持图像输入的模型。使用自定义模型名时，请选择对应类型。</div>
        </el-form-item>

        <el-form-item label="API Key" prop="api_key">
          <el-input
            v-model="form.api_key"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="请输入 API Key"
          />
          <div class="field-help">
            <template v-if="isCreateMode">新建配置必须填写 API Key。</template>
            <template v-else-if="apiKeyConfigured">
              留空保留已配置密钥。
              <el-tag type="success" effect="plain" size="small">已配置</el-tag>
            </template>
            <el-text v-else-if="!loading && !loadError" type="warning" size="small">原密钥无法读取，请重新填写 API Key。保存后仅更新当前模型。</el-text>
          </div>
        </el-form-item>

        <div class="form-grid">
          <el-form-item label="请求超时（秒）" prop="timeout_seconds">
            <el-input-number v-model="form.timeout_seconds" :min="1" :max="120" :precision="0" controls-position="right" />
            <div class="field-help">用于平台普通模型请求及旧版执行器。执行器 1.26 起使用 Midscene 默认请求超时。</div>
          </el-form-item>
          <el-form-item label="旧版执行器单步超时（秒）" prop="step_timeout_seconds">
            <el-input-number v-model="form.step_timeout_seconds" :min="1" :max="3600" :precision="0" controls-position="right" />
            <div class="field-help">仅用于 1.7 至 1.25 版执行器。新版遵循 Midscene Test 默认设置。</div>
          </el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="视觉代理总并发">
            <el-input-number v-model="form.gateway_concurrency" :min="1" :max="100" :precision="0" controls-position="right" />
          </el-form-item>
          <el-form-item label="单节点并发">
            <el-input-number v-model="form.gateway_per_node" :min="1" :max="form.gateway_concurrency" :precision="0" controls-position="right" />
          </el-form-item>
          <el-form-item label="最大排队请求数">
            <el-input-number v-model="form.gateway_queue" :min="0" :max="500" :precision="0" controls-position="right" />
            <div class="field-help">仅用于独立视觉代理。设为 0 时，繁忙请求直接交由执行器稍后重试。</div>
          </el-form-item>
        </div>
        <el-form-item label="启用状态" prop="is_enabled">
          <el-switch v-model="form.is_enabled" active-text="启用" inactive-text="禁用" />
        </el-form-item>

        <el-alert
          v-if="saveError"
          class="error-alert"
          type="error"
          :title="saveError"
          :closable="false"
          show-icon
        />
        <div class="form-actions">
          <el-button @click="goBack">取消</el-button>
          <el-button type="primary" :loading="saving" :disabled="loading || !!loadError" @click="handleSubmit">保存</el-button>
        </div>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createAiModel, getAiModel, updateAiModel } from '@/api/aiModels'

const route = useRoute()
const router = useRouter()
const formRef = ref()
const saving = ref(false)
const loading = ref(false)
const loadError = ref('')
const saveError = ref('')
const apiKeyConfigured = ref(false)
const originalBaseUrl = ref('')
const families = ['qwen3', 'qwen3-vl', 'qwen2.5-vl', 'qwen4', 'doubao-vision', 'doubao-seed',
  'gemini', 'gpt-5', 'gpt-6', 'glm-v', 'kimi', 'kimi3', 'deepseek', 'vlm-ui-tars']

const form = reactive({
  name: '',
  base_url: '',
  model_identifier: '',
  midscene_family: '',
  api_key: '',
  timeout_seconds: 30,
  step_timeout_seconds: 300,
  gateway_concurrency: 10, gateway_per_node: 1, gateway_queue: 100,
  is_enabled: true,
})

const isCreateMode = computed(() => !route.params.id)
const shouldRequireNewKey = computed(() => !isCreateMode.value
  && Boolean(originalBaseUrl.value)
  && form.base_url !== originalBaseUrl.value)

const rules = computed(() => ({
  name: [{ required: true, message: '请输入显示名称', trigger: 'blur' }],
  base_url: [
    { required: true, message: '请输入服务地址', trigger: 'blur' },
    { type: 'url', message: '请输入有效的服务地址', trigger: 'blur' },
  ],
  model_identifier: [{ required: true, message: '请输入模型标识', trigger: 'blur' }],
  api_key: [{ required: isCreateMode.value || !apiKeyConfigured.value, whitespace: true, message: '请输入 API Key', trigger: 'blur' }],
  timeout_seconds: [{ required: true, type: 'number', message: '请输入 1 到 120 秒的超时值', trigger: 'change' }],
  step_timeout_seconds: [{ required: true, type: 'integer', min: 1, max: 3600, message: '请输入 1 到 3600 秒的整数', trigger: 'change' }],
}))

const readErrorMessage = (error, fallback) => {
  const responseData = error?.response?.data
  if (typeof responseData?.detail === 'string') return responseData.detail
  if (typeof responseData?.message === 'string') return responseData.message
  if (responseData && typeof responseData === 'object') {
    const firstFieldError = Object.values(responseData).flat().find(value => typeof value === 'string')
    if (firstFieldError) return firstFieldError
  }
  return fallback
}

const resetForm = () => {
  saveError.value = ''
  form.name = ''
  form.base_url = ''
  form.model_identifier = ''
  form.midscene_family = ''
  form.api_key = ''
  form.timeout_seconds = 30
  form.step_timeout_seconds = 300
  Object.assign(form, { gateway_concurrency: 10, gateway_per_node: 1, gateway_queue: 100 })
  form.is_enabled = true
  apiKeyConfigured.value = false
  originalBaseUrl.value = ''
}

const loadModelConfig = async () => {
  loadError.value = ''
  resetForm()
  if (isCreateMode.value) return

  loading.value = true
  try {
    const config = await getAiModel(route.params.id)
    form.name = config.name || ''
    form.base_url = config.base_url || ''
    form.model_identifier = config.model_identifier || ''
    form.midscene_family = config.midscene_family || ''
    form.timeout_seconds = config.timeout_seconds || 30
    form.step_timeout_seconds = config.step_timeout_seconds ?? 300
    form.gateway_concurrency = config.gateway_concurrency ?? 10
    form.gateway_per_node = config.gateway_per_node ?? 1
    form.gateway_queue = config.gateway_queue ?? 100
    form.is_enabled = Boolean(config.is_enabled)
    apiKeyConfigured.value = Boolean(config.api_key_configured)
    originalBaseUrl.value = form.base_url
  } catch (error) {
    loadError.value = readErrorMessage(error, '获取模型配置失败，请返回列表后重试。')
  } finally {
    loading.value = false
  }
}

const goBack = () => router.push({ name: 'AiModelList' })

const handleSubmit = async () => {
  if (!formRef.value || loading.value || saving.value) return
  saving.value = true
  saveError.value = ''
  try {
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) return

    if (shouldRequireNewKey.value && !form.api_key.trim()) {
      saveError.value = '服务地址已变更，请重新输入 API Key。'
      return
    }

    const payload = {
      name: form.name.trim(),
      base_url: form.base_url.trim(),
      model_identifier: form.model_identifier.trim(),
      midscene_family: form.midscene_family,
      timeout_seconds: form.timeout_seconds,
      step_timeout_seconds: form.step_timeout_seconds,
      gateway_concurrency: form.gateway_concurrency,
      gateway_per_node: form.gateway_per_node,
      gateway_queue: form.gateway_queue,
      is_enabled: form.is_enabled,
    }
    if (form.api_key.trim()) payload.api_key = form.api_key.trim()

    if (isCreateMode.value) {
      await createAiModel(payload)
      ElMessage.success('模型配置已添加')
    } else {
      await updateAiModel(route.params.id, payload)
      ElMessage.success('模型配置已更新')
    }
    goBack()
  } catch (error) {
    saveError.value = readErrorMessage(error, '保存模型配置失败，请检查后端日志 backend_exception.log。')
  } finally {
    saving.value = false
  }
}

onMounted(loadModelConfig)
watch(() => route.params.id, loadModelConfig)
</script>

<style scoped>
.ai-model-form-page {
  padding-bottom: 32px;
}

.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.page-header h1,
.page-header p {
  margin: 0;
}

.page-header h1 {
  color: #1f2d3d;
  font-size: 20px;
  font-weight: 600;
}

.page-header p,
.field-help {
  color: #667085;
  font-size: 12px;
  line-height: 1.5;
}

.page-header p {
  margin-top: 4px;
}

.error-alert,
.endpoint-alert {
  margin-bottom: 16px;
}

.form-card {
  padding: 4px 8px;
}
.form-card :deep(.el-form) {
  max-inline-size: 760px;
}

.field-help {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
}

.form-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 20px;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

@media (max-width: 767px) {
  .page-header {
    flex-direction: column;
  }

  .form-grid {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
</style>

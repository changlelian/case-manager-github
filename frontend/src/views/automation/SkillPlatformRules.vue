<template>
  <section>
    <h3>自动准备前置条件 <el-tag type="info" size="small">所有项目</el-tag></h3>
    <el-alert v-if="loadError" type="error" :closable="false" title="读取平台规则失败">
      <el-button link type="primary" @click="loadPolicy">重试</el-button>
    </el-alert>
    <div v-else v-loading="loading" class="preparation-policy">
      <el-form v-if="!loading" :model="policy" :disabled="saving" inline>
        <el-form-item label="按用例自动准备">
          <el-switch v-model="policy.enabled" aria-label="按用例自动准备" />
        </el-form-item>
        <el-form-item v-if="policy.enabled" label="列表权限">
          <el-select v-model="policy.list_mode" aria-label="列表权限" style="width: 168px">
            <el-option label="关闭列表操作" value="off" />
            <el-option label="只读查找" value="read" />
            <el-option label="查找并按用例选择" value="select" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="policy.enabled" label="每条最多操作次数">
          <el-input-number v-model="policy.max_actions" aria-label="每条最多操作次数" controls-position="right"
            :min="1" :max="10" :precision="0" />
        </el-form-item>
        <el-form-item v-if="policy.enabled" label="每条时限（秒）">
          <el-input-number v-model="policy.timeout_seconds" aria-label="每条时限（秒）" controls-position="right"
            :min="10" :max="600" :precision="0" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" :disabled="policy.enabled && (!policy.max_actions || !policy.timeout_seconds)"
            @click="savePolicy">保存设置</el-button>
        </el-form-item>
      </el-form>
      <p v-if="policy.enabled">执行器 v1.41.0 起，每行前置条件独立计时、计次。准备、断言和收尾共用该条额度，进入下一条时重置。旧版执行器整条用例共用额度。</p>
      <p v-if="policy.enabled">即使没有填写前置条件，执行器也会在用例开始前检查页面，保留需要的页面，必要时清理遮挡。遇到未保存的修改或无法安全恢复时暂停任务。</p>
      <p v-if="policy.enabled">页面恢复最多操作 3 次，限时 90 秒。上方设置更低时按较低值执行。恢复和前置准备分别计数、计时。</p>
      <template v-if="policy.enabled">
        <p>执行器 v1.37 起，Midscene 根据用例、测试数据、Skill 和当前画面逐条处理前置条件，先准备、再断言。已满足时直接核验，不提前执行正式步骤。</p>
        <p class="operation-note">前置准备可能登录或切换账号、增删业务数据、提交订单或操作硬件。请使用测试环境，并在 Skill 中写明禁止操作。</p>
        <p v-if="policy.list_mode === 'select'">需要的记录不存在时可按用例创建。同名时结合测试数据和记录详情选择。</p>
        <p v-else-if="policy.list_mode === 'read'">列表仅可只读查找，不切换选项。</p>
        <p>在应用概览 Skill 的「执行约束」中选择前置条件准备方式。Windows 和 Android 均支持按 Skill 自动准备。</p>
      </template>
      <p v-else-if="!loading">关闭后只核验前置条件，未通过时阻塞当前用例。</p>
      <p>保存后对新建任务生效。重跑保留原任务的脚本和规则。</p>
    </div>
  </section>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getPreparationPolicy, savePreparationPolicy } from '@/api/applicationSkills'

const policy = reactive({})
const loading = ref(true)
const saving = ref(false)
const loadError = ref(false)

async function loadPolicy() {
  loading.value = true
  loadError.value = false
  try {
    Object.assign(policy, { list_mode: 'off' }, await getPreparationPolicy())
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function savePolicy() {
  saving.value = true
  try {
    Object.assign(policy, await savePreparationPolicy({
      enabled: policy.enabled, max_actions: policy.max_actions ?? 10, timeout_seconds: policy.timeout_seconds ?? 600,
      list_mode: policy.list_mode,
    }))
    ElMessage.success('已保存，对新建任务生效')
  } catch {
    ElMessage.error('保存平台规则失败，请检查设置后重试')
  } finally {
    saving.value = false
  }
}

onMounted(loadPolicy)
</script>

<style scoped>
.preparation-policy { margin-bottom: 22px; border: 1px solid var(--el-border-color-lighter); padding: 16px; border-radius: 4px; }
.preparation-policy .el-form-item { margin-bottom: 6px; margin-right: 20px; }
.preparation-policy .el-input-number { width: 108px; }
.preparation-policy p { margin-top: 6px; line-height: 1.6; }
.preparation-policy .operation-note { color: var(--el-color-warning-dark-2); }
h3 { display: flex; gap: 10px; align-items: center; margin: 5px 0 12px; font-size: 15px; }
p { font-size: 13px; color: var(--el-text-color-regular); margin: 12px 0 0; }
</style>

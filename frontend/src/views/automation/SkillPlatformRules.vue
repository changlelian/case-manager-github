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
            <el-option label="仅常规导航" value="off" />
            <el-option label="只读查找" value="read" />
            <el-option label="查找并按用例选择" value="select" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="policy.enabled" label="最多操作次数">
          <el-input-number v-model="policy.max_actions" aria-label="最多操作次数" controls-position="right"
            :min="1" :max="10" :precision="0" />
        </el-form-item>
        <el-form-item v-if="policy.enabled" label="准备时限（秒）">
          <el-input-number v-model="policy.timeout_seconds" aria-label="准备时限（秒）" controls-position="right"
            :min="10" :max="600" :precision="0" />
        </el-form-item>
        <el-form-item v-if="policy.enabled && policy.list_mode === 'select'" label="允许新建测试工件库">
          <el-switch v-model="policy.allow_test_data" aria-label="允许新建测试工件库" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" :disabled="policy.enabled && (!policy.max_actions || !policy.timeout_seconds || (policy.list_mode === 'select' && policy.allow_test_data && policy.max_actions < 9))"
            @click="savePolicy">保存设置</el-button>
        </el-form-item>
      </el-form>
      <p v-if="policy.enabled">执行前先检查应用是否就绪。对允许操作的用例前置条件，Midscene 按原顺序先准备、再断言。已满足时跳过操作，仍会核验。所有前置条件通过后才执行正式步骤。</p>
      <p v-if="policy.enabled && policy.list_mode !== 'off'">列表查找会结合用例和 Skill 核对选项。<template v-if="policy.list_mode === 'select'">仅在前置条件明确指定当前选项时选择唯一匹配的已有记录。</template><template v-else>只读查找不会切换选项。</template></p>
      <p v-if="policy.enabled && policy.list_mode === 'select' && policy.allow_test_data" class="creation-note">
        仅适用于旧版 Windows 执行流程。Midscene Test 不会自动创建缺失的数据。旧版最多操作次数需设为 9 或 10，前置条件分两行填写，例如 <code>当前库为“测试_示例”。</code> 和
        <code>允许自动新建测试工件库“测试_示例”。</code> 名称须以「测试_」开头。完整清单中缺失时才可新建，操作员为「自动化测试」。记录会保留，请勿在生产环境启用。
      </p>
      <p v-if="policy.enabled">Windows 执行器 1.27 起，若用例要求传感器已连接，且应用概览 Skill 指定唯一目标 IP，断开时可自动连接一次。已连接时复用，不切换设备，不操作激光。请在任务预检中核对目标。</p>
      <p v-else-if="!loading">关闭后只核验前置条件，未通过时阻塞当前用例。</p>
      <p>保存后对新建任务生效。重跑保留原任务的脚本和规则。</p>
    </div>
    <p>执行器只会在授权范围内操作，Skill 正文不能授予设备权限。</p>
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
      enabled: policy.enabled, max_actions: policy.max_actions ?? 10, timeout_seconds: policy.timeout_seconds ?? 180,
      list_mode: policy.list_mode, allow_test_data: policy.enabled && policy.list_mode === 'select' && !!policy.allow_test_data,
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
.preparation-policy .creation-note { color: var(--el-color-warning-dark-2); }
h3 { display: flex; gap: 10px; align-items: center; margin: 5px 0 12px; font-size: 15px; }
p { font-size: 13px; color: var(--el-text-color-regular); margin: 12px 0 0; }
</style>

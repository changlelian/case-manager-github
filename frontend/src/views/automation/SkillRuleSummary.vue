<template>
  <dl class="rule-summary">
    <div><dt>验证方式</dt><dd>{{ verificationLabels[verificationMode(rules)] }}</dd></div>
    <div v-if="rules?.failure_recovery"><dt>用例失败后</dt><dd>{{ recoveryLabels[rules.failure_recovery] }}</dd></div>
    <div v-if="rules?.preparation?.mode === 'case'">
      <dt>前置准备</dt>
      <dd>{{ rules.preparation.planner ? 'Midscene 逐步准备，最多操作' : '按前置条件自动导航，最多点击' }} {{ rules.preparation.max_actions }} 次，限时 {{ rules.preparation.timeout_seconds }} 秒<template v-if="rules.preparation.list_mode">，{{ rules.preparation.list_mode === 'select' ? '列表查找并按用例选择' : '列表只读查找' }}</template><template v-if="rules.preparation.allow_test_data">，允许新建指定测试工件库</template></dd>
    </div>
    <div v-else-if="rules?.check_preconditions"><dt>用例前置</dt><dd>逐条核对，无法确认时停止该用例</dd></div>
    <div v-if="rules?.preparation?.sensor"><dt>自动连接</dt><dd>已连接时复用，断开时连接 {{ rules.preparation.sensor.ip || '唯一授权设备，多台时停止' }}</dd></div>
    <div v-else-if="rules?.prepare_sensor"><dt>传感器连接</dt><dd>按 Skill 自动准备，{{ rules.reuse_sensor_ip || '仅限唯一授权设备，多台时停止' }}</dd></div>
    <div v-else-if="rules?.reuse_sensor_ip || rules?.sensor_setup"><dt>连接复用</dt><dd>核对传感器 {{ rules.reuse_sensor_ip || rules.sensor_setup.ip }}，已连接时跳过连接准备</dd></div>
    <div v-if="rules?.require_data || rules?.require_device">
      <dt>提交前必填</dt>
      <dd>{{ [rules.require_data && '测试数据', rules.require_device && '测试设备'].filter(Boolean).join('、') }}</dd>
    </div>
    <div v-for="item in fields" :key="item.key">
      <dt>{{ item.title }}</dt>
      <dd>{{ [rules[item.key]].flat().join('\n') }}</dd>
    </div>
  </dl>
</template>

<script setup>
import { computed } from 'vue'
import { desktopFields, recoveryLabels, verificationLabels, verificationMode } from './skillRules'

const props = defineProps({ rules: Object })
const fields = computed(() => desktopFields.filter(({ key }) => props.rules?.[key]?.length))
</script>

<style scoped>
.rule-summary { margin: 0; font-size: 13px; line-height: 1.6; }
.rule-summary div { display: flex; gap: 12px; padding: 6px 0; }
dt { flex: 0 0 76px; color: var(--el-text-color-secondary); }
dd { margin: 0; overflow-wrap: anywhere; white-space: pre-wrap; }
</style>

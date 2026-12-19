<template>
  <dl class="rule-summary">
    <div><dt>验证方式</dt><dd>{{ verificationLabels[verificationMode(rules)] }}</dd></div>
    <div v-if="rules?.failure_recovery"><dt>用例失败后</dt><dd>{{ recoveryLabels[rules.failure_recovery] }}</dd></div>
    <div v-if="rules?.preparation">
      <dt>前置准备</dt>
      <dd>{{ rules.preparation.mode === 'goal' ? '按目标准备' : '自动准备' }}，每条最多操作 {{ rules.preparation.max_actions }} 次，限时 {{ rules.preparation.timeout_seconds }} 秒
        <template v-if="rules.preparation.list_mode">，{{ listLabels[rules.preparation.list_mode] }}</template>
      </dd>
    </div>
    <div v-else-if="rules?.check_preconditions"><dt>用例前置</dt><dd>逐条核对，无法确认时停止该用例</dd></div>
    <div v-if="rules?.preparation?.skill_scope"><dt>准备方式</dt><dd>按 Skill 自动准备 {{ rules.preparation.skill_scope.ip || '' }}</dd></div>
    <div v-else-if="rules?.preparation?.sensor"><dt>首次连接</dt><dd>已连接时复用，需要连接时仅允许 {{ rules.preparation.sensor.ip || '唯一授权设备，多台时停止' }}</dd></div>
    <div v-else-if="rules?.preparation?.sensor_check_reason"><dt>仅核对连接</dt><dd>{{ rules.preparation.sensor_check_reason }}</dd></div>
    <div v-else-if="rules?.preparation_mode === 'check'"><dt>准备方式</dt><dd>仅检查前置条件</dd></div>
    <div v-else-if="rules?.preparation_mode === 'skill' || rules?.prepare_sensor"><dt>准备方式</dt><dd>按 Skill 自动准备 {{ rules.reuse_sensor_ip || '' }}</dd></div>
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
import { listLabels, desktopFields, recoveryLabels, verificationLabels, verificationMode } from './skillRules'

const props = defineProps({ rules: Object })
const fields = computed(() => desktopFields.filter(({ key }) => props.rules?.[key]?.length))
</script>

<style scoped>
.rule-summary { margin: 0; font-size: 13px; line-height: 1.6; }
.rule-summary div { display: flex; gap: 12px; padding: 6px 0; }
dt { flex: 0 0 76px; color: var(--el-text-color-secondary); }
dd { margin: 0; overflow-wrap: anywhere; white-space: pre-wrap; }
</style>

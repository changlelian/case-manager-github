<template>
  <AutomationStatus v-if="['running', 'cancelling', 'stopped'].includes(status)" :status="status" />
  <el-tag v-else :type="types[status] || 'info'" size="small" effect="light">
    {{ caseStatusLabels[status] || '未执行' }}
  </el-tag>
</template>

<script setup>
import AutomationStatus from './AutomationStatus.vue'
import { caseStatusLabels } from './executionLogs'

defineProps({ status: String })
const types = { passed: 'success', failed: 'danger', error: 'danger', uncertain: 'warning', blocked: 'warning' }
</script>

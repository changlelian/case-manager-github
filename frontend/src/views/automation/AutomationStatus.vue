<template>
  <el-tag v-if="item" size="small" :type="item.type" class="run-status">
    <el-icon :class="{ 'is-loading': status === 'running' }" aria-hidden="true">
      <component :is="item.icon" />
    </el-icon>
    {{ item.label }}
  </el-tag>
  <span v-else>—</span>
</template>

<script>
import { CircleCheckFilled, CircleClose, Clock, Loading, RemoveFilled, VideoPause, WarningFilled } from '@element-plus/icons-vue'

export const statuses = {
  queued: { label: '排队中', type: 'info', icon: Clock },
  running: { label: '执行中', type: 'primary', icon: Loading },
  cancelling: { label: '停止中', type: 'warning', icon: VideoPause },
  completed: { label: '已完成', type: 'success', icon: CircleCheckFilled },
  cancelled: { label: '已取消', type: 'info', icon: CircleClose },
  interrupted: { label: '已中断', type: 'danger', icon: WarningFilled },
}
const stopped = { label: '已停止', type: 'warning', icon: RemoveFilled }
</script>

<script setup>
import { computed } from 'vue'
const props = defineProps({ status: String, started: Boolean })
const item = computed(() => props.status === 'stopped' || (props.status === 'cancelled' && props.started)
  ? stopped : statuses[props.status])
</script>

<style scoped>
.run-status { height: 23px; padding-inline: 7px; vertical-align: middle; }
.run-status :deep(.el-tag__content) { display: inline-flex; align-items: center; gap: 4px; }
.run-status .el-icon { font-size: 14px; }
.run-status .is-loading { animation: run-spin .9s linear infinite; }
@keyframes run-spin { to { transform: rotate(360deg); } }
</style>

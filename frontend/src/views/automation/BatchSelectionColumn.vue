<template>
  <el-table-column width="46" align="center" fixed="left">
    <template #header>
      <el-checkbox :aria-label="'全选本页可删除的' + batch.label" :disabled="!batch.canSelectAll"
        :model-value="batch.allSelected" :indeterminate="batch.indeterminate" @change="batch.selectAll" />
    </template>
    <template #default="{ row }">
      <el-checkbox :aria-label="`选择${batch.label} ${row.name} #${row.id}`" :title="batch.disabledReason(row)"
        :disabled="batch.busy || !!batch.disabledReason(row)" :model-value="batch.checked(row.id)"
        @change="batch.toggle(row, $event)" />
    </template>
  </el-table-column>
</template>

<script setup>
defineProps({ batch: { type: Object, required: true } })
</script>

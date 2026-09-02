<template>
  <TestCaseForm
    v-model:visible="visible"
    :mode="mode"
    :test-case-id="testCaseId"
    @close="handleClose"
    @update:mode="mode = $event"
  />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import TestCaseForm from './TestCaseForm.vue'

const route = useRoute()
const router = useRouter()
const visible = ref(true)
const mode = ref('view')
const testCaseId = computed(() => route.params.id)

const handleClose = () => {
  router.replace({ name: 'Dashboard' })
}
</script>

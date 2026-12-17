<template>
  <div>
    <TestCaseForm
      v-model:visible="visible"
      :mode="mode"
      :test-case-id="testCaseId"
      append-to-body
      @saved="emit('saved')"
      @close="handleClose"
      @update:mode="mode = $event"
    />
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import TestCaseForm from './TestCaseForm.vue'

const props = defineProps({
  initialMode: { type: String, default: 'view' },
})
const emit = defineEmits(['saved'])
const route = useRoute()
const router = useRouter()
const visible = ref(true)
const mode = ref(props.initialMode)
const testCaseId = computed(() => route.params.id)
watch([testCaseId, () => props.initialMode], () => {
  if (!testCaseId.value) return
  mode.value = props.initialMode
  visible.value = true
})

const handleClose = () => {
  const parent = route.meta.parentPage
  const back = router.options.history.state.back
  if (parent && back && router.resolve(back).name === parent) router.back()
  else router.replace({ name: parent || 'Dashboard' })
}
</script>

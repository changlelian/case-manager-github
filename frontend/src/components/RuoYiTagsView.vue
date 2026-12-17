<template>
  <nav ref="strip" class="tags-view-container" aria-label="已打开页面">
    <div
      v-for="tab in tabs"
      :key="tab.path"
      class="tags-view-item"
      :class="{ active: tab.path === page.path }"
    >
      <router-link :to="tab.fullPath" aria-current-value="page">
        {{ tab.title }}
      </router-link>
      <button
        v-if="tab.path !== homePath"
        type="button"
        :aria-label="`关闭 ${tab.title}`"
        @click="closeTab(tab)"
      >
        <el-icon><Close /></el-icon>
      </button>
    </div>
  </nav>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Close } from '@element-plus/icons-vue'

const props = defineProps({
  page: { type: Object, required: true },
  title: { type: String, required: true },
})
const router = useRouter()
const homePath = router.resolve({ name: 'Dashboard' }).path
const strip = ref(null)
const tabs = ref([{ path: homePath, fullPath: homePath, title: '仪表盘' }])

watch([() => props.page.fullPath, () => props.title], async () => {
  if (!props.page.name || !props.title) return

  const existing = tabs.value.find(tab => tab.path === props.page.path)
  const current = { path: props.page.path, fullPath: props.page.fullPath, title: props.title }
  if (existing) Object.assign(existing, current)
  else tabs.value.push(current)

  await nextTick()
  const active = strip.value?.querySelector('.active')
  if (active && active.offsetLeft < strip.value.scrollLeft) {
    strip.value.scrollLeft = active.offsetLeft
  } else if (active && active.offsetLeft + active.offsetWidth > strip.value.scrollLeft + strip.value.clientWidth) {
    strip.value.scrollLeft = active.offsetLeft + active.offsetWidth - strip.value.clientWidth
  }
}, { immediate: true })

async function closeTab(tab) {
  if (tab.path === props.page.path) {
    const index = tabs.value.indexOf(tab)
    const adjacent = tabs.value[index - 1] || tabs.value[0]
    await router.push(adjacent.fullPath)
    if (props.page.path === tab.path) return
  }
  tabs.value = tabs.value.filter(item => item.path !== tab.path)
}
</script>

<style scoped>
.tags-view-container {
  position: relative;
  display: flex;
  flex: 0 0 44px;
  align-items: center;
  gap: 6px;
  padding-inline: 20px;
  overflow: auto hidden;
  scrollbar-width: thin;
  background: #f8fafc;
  border-bottom: 1px solid #e5eaf1;
}
.tags-view-item {
  display: flex;
  flex: none;
  align-items: center;
  border: 1px solid #e1e7ef;
  border-radius: 7px;
  background: #fff;
  color: #4c5c72;
  font-size: 13px;
  line-height: 28px;
}
.tags-view-item a {
  padding-inline: 10px;
  color: inherit;
}
.tags-view-item.active {
  border-color: #c6dcff;
  background: #edf4ff;
  color: #21569a;
  font-weight: 600;
}
.tags-view-item button {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  color: inherit;
  background: transparent;
  cursor: pointer;
}
.tags-view-item button:hover {
  background: rgb(0 0 0 / 8%);
}
</style>

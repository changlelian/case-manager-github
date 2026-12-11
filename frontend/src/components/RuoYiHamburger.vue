<template>
  <button type="button" class="hamburger-button" :aria-expanded="isActive" aria-label="切换侧边栏" @click="emit('toggleClick')">
    <svg
      :class="{'is-active':isActive}"
      class="hamburger"
      viewBox="0 0 1024 1024"
      xmlns="http://www.w3.org/2000/svg"
      width="64"
      height="64"
      fill="currentColor"
    >
      <path d="M408 442h480c4.4 0 8-3.6 8-8v-56c0-4.4-3.6-8-8-8H408c-4.4 0-8 3.6-8 8v56c0 4.4 3.6 8 8 8zm-8 204c0 4.4 3.6 8 8 8h480c4.4 0 8-3.6 8-8v-56c0-4.4-3.6-8-8-8H408c-4.4 0-8 3.6-8 8v56zm504-486H120c-4.4 0-8 3.6-8 8v56c0 4.4 3.6 8 8 8h784c4.4 0 8-3.6 8-8v-56c0-4.4-3.6-8-8-8zm0 632H120c-4.4 0-8 3.6-8 8v56c0 4.4 3.6 8 8 8h784c4.4 0 8-3.6 8-8v-56c0-4.4-3.6-8-8-8zM142.4 642.1L298.7 519a8.84 8.84 0 0 0 0-13.9L142.4 381.9c-5.8-4.6-14.4-.5-14.4 6.9v246.3a8.9 8.9 0 0 0 14.4 7z" />
    </svg>
  </button>
</template>

<script setup>
defineProps({
  isActive: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['toggleClick'])
</script>

<style scoped>
.hamburger-button {
  width: 38px;
  height: 38px;
  padding: 0;
  flex: none;
  border: 1px solid #e5eaf1;
  border-radius: 10px;
  color: #34445b;
  background: #fff;
  cursor: pointer;
}
.hamburger-button:hover {
  background: #f1f6fd;
}
.hamburger-button:focus-visible {
  outline: 2px solid #3b82f6;
  outline-offset: 2px;
}
.hamburger {
  display: inline-block;
  vertical-align: middle;
  width: 17px;
  height: 17px;
}

.hamburger.is-active {
  transform: rotate(180deg);
}
</style>

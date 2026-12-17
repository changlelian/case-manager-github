<template>
  <el-tooltip :trigger="['hover', 'focus']" :trigger-keys="[]" :hide-after="100" placement="top" effect="light">
    <template #content>
      <div class="hint-content" :class="{ detailed: $slots.default }">
        <strong>{{ title }}</strong>
        <slot><div>{{ help }}</div></slot>
      </div>
    </template>
    <button type="button" class="help-hint" :aria-label="`${title}说明`"
      @click.stop="$event.currentTarget.focus()" @keydown.enter.stop @keydown.space.stop>
      <QuestionFilled aria-hidden="true" />
    </button>
  </el-tooltip>
</template>

<script setup>
import { QuestionFilled } from '@element-plus/icons-vue'

defineProps({
  title: { type: String, required: true },
  help: { type: String, default: '' },
})
</script>

<style scoped>
.help-hint {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  vertical-align: middle;
  width: 22px;
  height: 22px;
  margin-inline-start: 3px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: inherit;
  opacity: .64;
  cursor: help;
}
.help-hint svg { width: 15px; height: 15px; fill: currentColor; }
.help-hint:hover, .help-hint:focus-visible { opacity: 1; background: var(--el-color-primary-light-9); color: var(--el-color-primary-dark-2); }
.help-hint:focus-visible { outline: 2px solid var(--el-color-primary); }
.hint-content { width: min(270px, 72vw); white-space: normal; font-size: 13px; line-height: 1.65; color: var(--el-text-color-regular); }
.hint-content strong { display: block; margin-bottom: 3px; color: var(--el-text-color-primary); }
.hint-content.detailed { width: min(370px, 76vw); max-height: 48vh; overflow: auto; overflow-wrap: anywhere; }
</style>

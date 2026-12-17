<template>
  <el-sub-menu v-if="item.children" :index="item.path" teleported>
    <template #title>
      <svg class="svg-icon" aria-hidden="true" :style="iconStyle" />
      <span class="menu-title">{{ item.title }}</span>
    </template>
    <SidebarItem v-for="child in item.children" :key="child.path" :item="child" :active-menu="activeMenu" :nested="true" />
  </el-sub-menu>
  <router-link v-else :to="item.path" custom v-slot="{ href, navigate }">
    <el-menu-item :index="item.path" :class="{ 'submenu-title-noDropdown': !nested }" @click="navigate">
      <svg class="svg-icon" aria-hidden="true" :style="iconStyle" />
      <template #title>
        <a class="menu-title" :href="href" :aria-current="activeMenu === item.path ? 'page' : undefined" @click.stop="navigate">
          {{ item.title }}
        </a>
        <HelpHint v-if="item.help" :title="item.title" :help="item.help" />
      </template>
    </el-menu-item>
  </router-link>
</template>

<script setup>
import { computed } from 'vue'
import HelpHint from '@/components/HelpHint.vue'

const props = defineProps({
  item: { type: Object, required: true },
  activeMenu: { type: String, required: true },
  nested: Boolean
})
const iconUrls = import.meta.glob('@/assets/ruoyi/icons/*.svg', {
  eager: true,
  query: '?url',
  import: 'default'
})
const iconStyle = computed(() => ({
  maskImage: `url("${iconUrls[`/src/assets/ruoyi/icons/${props.item.icon}.svg`]}")`
}))
</script>

<style scoped>
.svg-icon {
  flex: none;
  width: 16px;
  height: 16px;
  margin-right: 10px;
  vertical-align: middle;
  background: currentColor;
  mask-position: center;
  mask-repeat: no-repeat;
  mask-size: contain;
}
a.menu-title {
  width: auto !important;
  color: inherit;
  vertical-align: middle;
}
.el-menu--collapse .el-sub-menu__title > .svg-icon {
  margin-left: 20px;
}
</style>

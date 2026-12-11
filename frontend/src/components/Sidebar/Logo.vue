<template>
  <div class="sidebar-logo-container">
    <router-link class="sidebar-logo-link" to="/dashboard" aria-label="测试管理平台">
      <img :src="logo" class="sidebar-logo" alt="" />
      <h1 v-if="!collapsed" class="sidebar-title">测试管理平台</h1>
    </router-link>
  </div>
</template>

<script setup>
import logo from '@/assets/ruoyi/logo.png'

defineProps({ collapsed: Boolean })
</script>

<style scoped>
.sidebar-logo-container {
  height: 64px;
  overflow: hidden;
  border-bottom: 1px solid #ffffff14;
}
.sidebar-logo-container .sidebar-logo-link {
  display: flex;
  height: 100%;
  align-items: center;
  padding-inline: 11px;
  gap: 10px;
  white-space: nowrap;
}
.sidebar-logo {
  width: 32px;
  height: 32px;
  flex: none;
  padding: 5px;
  border-radius: 9px;
  background: #27384c;
}
.sidebar-title {
  margin: 0;
  color: #fff;
  font-size: 15px;
  font-weight: 650;
}
</style>

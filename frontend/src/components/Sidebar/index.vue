<template>
  <aside class="sidebar-container sidebar-theme-wrapper theme-dark has-logo" aria-label="主导航">
    <Logo :collapsed="collapsed" />
    <el-scrollbar wrap-class="scrollbar-wrapper">
      <el-menu
        ref="sidebarMenu"
        :default-active="activeMenu"
        :collapse="collapsed"
        :collapse-transition="false"
        background-color="#182438"
        text-color="#c4cfe0"
        active-text-color="#eaf3ff"
        class="theme-dark"
        mode="vertical"
        unique-opened
      >
        <SidebarItem v-for="item in sidebarItems" :key="item.path" :item="item" :active-menu="activeMenu" />
      </el-menu>
    </el-scrollbar>
  </aside>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import Logo from './Logo.vue'
import SidebarItem from './SidebarItem.vue'
import { canAccessRoute } from '@/router/permissions'
import { apiGuideLanguages, apiGuidePath } from '@/views/integrations/guideNavigation'
import { skillLabels } from '@/views/automation/skillLabels'
import '@/assets/ruoyi/sidebar.scss'

const props = defineProps({
  collapsed: Boolean,
  activeMenu: { type: String, required: true }
})

const router = useRouter()
const role = localStorage.getItem('user_role')
const sidebarMenu = ref(null)
const integrationsMenu = '/integrations'
const apiGuideMenu = '/integrations/api-menu'
const menu = [
  { path: '/dashboard', title: '仪表盘', icon: 'dashboard' },
  { path: '/statistics', title: '数据统计', icon: 'chart' },
  {
    path: '/config-menu', title: '配置管理', icon: 'nested', children: [
      { path: '/projects', title: '项目管理', icon: 'nested' },
      { path: '/versions', title: '版本管理', icon: 'tab' },
      { path: '/case-types', title: '用例类型管理', icon: 'dict' },
      { path: '/test-devices', title: '测试设备管理', icon: 'server' }
    ]
  },
  {
    path: '/testcase-menu', title: '用例管理', icon: 'list', children: [
      { path: '/testcases', title: '用例基线', icon: 'list' },
      { path: '/test-execution', title: '用例执行', icon: 'checkbox' }
    ]
  },
  {
    path: '/automation', title: 'AI自动化', icon: 'skill', children: [
      { path: '/automation/application-skills', ...skillLabels.application, icon: 'dict' },
      { path: '/automation/assets', title: '自动化资产', icon: 'execution-plan', help: '查看 Git 脚本、关联执行库用例，按版本复用。' },
      { path: '/automation/plans', title: '执行计划', icon: 'execution-plan', help: '从项目执行库版本选择自动化用例，解析并审核后形成执行计划；审核通过的计划可以创建执行任务。' },
      { path: '/automation/tasks', title: '自动执行', icon: 'auto-execution', help: '创建或从执行计划启动自动化任务，选择执行节点运行用例，查看执行进度与日志。' },
      { path: '/automation/reports', title: '测试报告', icon: 'test-report', help: '每次执行单独记录，可按用例查看 Midscene.js 报告。旧记录使用已保存的日志和截图回放。' },
      { path: '/automation/execution-nodes', title: '执行节点', icon: 'server' }
    ]
  },
  {
    path: '/organization-menu', title: '组织管理', icon: 'tree', children: [
      { path: '/departments', title: '部门管理', icon: 'tree' },
      { path: '/users', title: '人员管理', icon: 'user' }
    ]
  },
  {
    path: '/settings', title: '系统设置', icon: 'system', children: [
      { path: '/settings/notification', title: '通知设置', icon: 'message' },
      { path: '/settings/api-keys', title: 'API Key 管理', icon: 'dict' },
      { path: '/settings/git-repositories', title: 'Git 仓库管理', icon: 'server' },
      { path: '/settings/ai-models', title: 'AI 模型管理', icon: 'server' },
      { path: '/settings/ai-skills', title: 'AI 技能管理', icon: 'skill' }
    ]
  },
  {
    path: integrationsMenu, title: '二次开发', icon: 'nested', children: [
      {
        path: apiGuideMenu, title: 'API文档', icon: 'list', children: [
          { path: apiGuidePath, title: '概览', icon: 'list' },
          ...apiGuideLanguages.map(language => ({ ...language, icon: 'dict' }))
        ]
      },
      { path: '/integrations/mcp', title: 'MCP文档', icon: 'server' }
    ]
  },
  { path: '/recycle-bin', title: '回收站', icon: 'bug' }
]

function visibleItems(items) {
  return items.flatMap(item => {
    if (item.children) {
      const children = visibleItems(item.children)
      return children.length ? [{ ...item, children }] : []
    }
    return canAccessRoute(router.resolve(item.path).meta, role) ? [item] : []
  })
}

const sidebarItems = visibleItems(menu)

watch([sidebarMenu, () => props.activeMenu, () => props.collapsed], ([menu, activeMenu, collapsed]) => {
  if (!collapsed && (activeMenu === apiGuidePath || activeMenu.startsWith(apiGuidePath + '/'))) {
    menu?.open(integrationsMenu)
    menu?.open(apiGuideMenu)
  }
}, { flush: 'post' })
</script>

<style scoped>
.sidebar-container {
  background-color: #182438;
}
#app .sidebar-container.has-logo :deep(.el-scrollbar) {
  height: calc(100% - 64px);
}
.sidebar-container :deep(.el-menu) {
  padding: 10px 8px;
}
.sidebar-container :deep(.el-sub-menu .el-menu) {
  padding: 2px 0 4px;
  background: transparent;
}
#app .sidebar-container :deep(.el-menu-item),
#app .sidebar-container :deep(.el-sub-menu__title) {
  min-width: 0 !important;
  margin-block: 3px;
  border-radius: 8px;
  background-color: transparent;
}
#app .sidebar-container :deep(.el-menu-item.is-active) {
  background-color: #2a4568;
  font-weight: 600;
}
#app .sidebar-container :deep(.el-menu-item::before),
#app .sidebar-container :deep(.el-sub-menu__title::before) {
  border-radius: inherit;
}
#app .sidebar-container :deep(.el-sub-menu.is-active > .el-sub-menu__title) {
  color: #eaf3ff !important;
}
#app .sidebar-container :deep(.el-menu--collapse) {
  padding-inline: 0;
}
.sidebar-container :deep(.el-menu-item:focus-visible),
.sidebar-container :deep(.el-sub-menu__title:focus-visible) {
  outline: 2px solid #90bdff;
  outline-offset: -2px;
}
</style>

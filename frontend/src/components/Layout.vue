<template>
  <div class="app-wrapper" :class="{ mobile: isMobile, hideSidebar: !sidebarOpen, openSidebar: sidebarOpen }">
    <div v-if="isMobile && sidebarOpen" class="drawer-bg" @click="sidebarOpen = false" />
    <Sidebar :collapsed="isCollapse" :active-menu="activeMenu" :inert="isMobile && !sidebarOpen" />

    <div class="main-container">
      <el-header class="navbar" height="64px">
        <div class="header-left">
          <RuoYiHamburger :is-active="sidebarOpen" @toggle-click="sidebarOpen = !sidebarOpen" />
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-for="(item, index) in breadcrumbs" :key="index">
              {{ item.text }}
            </el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-popover
            v-model:visible="notificationVisible"
            placement="bottom"
            :width="300"
            trigger="click"
          >
            <template #reference>
              <button type="button" class="notification-badge" aria-label="通知">
                <el-badge :value="unreadCount" :hidden="unreadCount === 0" class="item">
                  <el-icon :class="{ 'has-unread': unreadCount > 0 }"><Bell /></el-icon>
                </el-badge>
              </button>
            </template>
            <div class="notification-list">
              <div class="notification-header">
                <span>通知</span>
                <el-button link type="primary" size="small" @click="handleMarkAllRead">全部已读</el-button>
              </div>
              <div v-if="notifications.length === 0" class="empty-notification">
                暂无通知
              </div>
              <div 
                v-for="item in notifications" 
                :key="item.id" 
                class="notification-item"
                :class="{ 'unread': !item.is_read }"
                @click="handleNotificationClick(item)"
              >
                <div class="notification-title">{{ item.title }}</div>
                <div class="notification-time">{{ new Date(item.created_at).toLocaleString() }}</div>
              </div>
            </div>
          </el-popover>

          <el-dropdown @command="handleCommand">
            <button type="button" class="el-dropdown-link" aria-label="账户菜单">
              <el-avatar :size="30" :icon="UserFilled" />
              <span class="username">{{ username }}</span>
              <el-icon class="el-icon--right"><arrow-down /></el-icon>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      
      <RuoYiTagsView :page="page" :title="breadcrumbs.map(item => item.text).join(' / ')" />
      <el-main class="app-main">
        <router-view />
      </el-main>
    </div>
    <AiChatWidget />
  </div>
</template>

<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, Bell, UserFilled } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import notificationApi from '@/api/notifications'
import { ElMessage } from 'element-plus'
import AiChatWidget from './AiChatWidget.vue'
import RuoYiHamburger from './RuoYiHamburger.vue'
import RuoYiTagsView from './RuoYiTagsView.vue'
import Sidebar from './Sidebar/index.vue'
import { skillLabels } from '@/views/automation/skillLabels'

const route = useRoute()
const router = useRouter()
// 子弹窗沿用父页面的导航和标签，逐条编辑用例时不新增标签。
const page = computed(() => route.meta.parentPage ? router.resolve({ name: route.meta.parentPage }) : route)
const projects = ref([])
const username = ref(localStorage.getItem('username') || '用户')
const mobileViewport = window.matchMedia('(max-width: 991px)')
const isMobile = ref(mobileViewport.matches)
const sidebarOpen = ref(!isMobile.value)
const isCollapse = computed(() => !isMobile.value && !sidebarOpen.value)

function updateViewport(event) {
  isMobile.value = event.matches
  sidebarOpen.value = !event.matches
}

watch(() => route.fullPath, () => {
  if (isMobile.value) sidebarOpen.value = false
})

// Notifications
const unreadCount = ref(0)
const notifications = ref([])
const notificationVisible = ref(false)
let pollTimer = null

const fetchUnreadCount = async () => {
  try {
    const res = await notificationApi.getUnreadCount()
    unreadCount.value = res.count
  } catch (e) {
    console.error(e)
  }
}

watch(notificationVisible, (val) => {
  if (val) {
    fetchNotifications()
  }
})

const fetchNotifications = async () => {
  try {
    const res = await notificationApi.getList({ page_size: 5 })
    notifications.value = res.results || []
  } catch (e) {
    console.error(e)
  }
}

const handleNotificationClick = async (item) => {
  if (!item.is_read) {
    try {
      await notificationApi.markRead(item.id)
      item.is_read = true
      unreadCount.value = Math.max(0, unreadCount.value - 1)
    } catch (e) {
      console.error(e)
    }
  }
  notificationVisible.value = false
  if (item.link) {
    router.push(item.link)
  }
}

const handleMarkAllRead = async () => {
  try {
    await notificationApi.markAllRead()
    notifications.value.forEach(n => n.is_read = true)
    unreadCount.value = 0
    ElMessage.success('已全部标记为已读')
  } catch (e) {
    ElMessage.error('操作失败')
  }
}

const fetchProjects = async () => {
  try {
    // 项目数据用于项目页深链接的面包屑显示。
    const res = await getProjects({ page_size: 100 })
    projects.value = res.results || []
  } catch (error) {
    console.error('Failed to fetch projects for sidebar', error)
  }
}

// 项目数据变化后刷新深链接面包屑名称。
watch(() => route.path, (newPath) => {
  if (newPath === '/projects' || newPath.startsWith('/projects')) {
    fetchProjects()
  }
})

onMounted(() => {
  mobileViewport.addEventListener('change', updateViewport)
  fetchProjects()
  window.addEventListener('project-updated', fetchProjects)
  window.addEventListener('notification-updated', fetchUnreadCount)
  
  fetchUnreadCount()
  pollTimer = setInterval(fetchUnreadCount, 30000) // Poll every 30s
})

onUnmounted(() => {
  mobileViewport.removeEventListener('change', updateViewport)
  window.removeEventListener('project-updated', fetchProjects)
  window.removeEventListener('notification-updated', fetchUnreadCount)
  if (pollTimer) clearInterval(pollTimer)
})

const activeMenu = computed(() => {
  if (['TaskAssignment', 'TestCaseExecutionCenter'].includes(route.name)) return '/test-execution'
  if (route.name === 'ProjectTestCaseList' || route.path.startsWith('/testcases')) {
    return route.query.library === 'dev_library' ? '/test-execution' : '/testcases'
  }
  if (route.path.startsWith('/settings/ai-models/')) return '/settings/ai-models'
  if (route.path.startsWith('/settings/ai-skills/')) return '/settings/ai-skills'
  return page.value.path
})

const breadcrumbs = computed(() => {
  const items = []
  
  if (route.name === 'ProjectTestCaseList' || (route.path.startsWith('/projects/') && route.path.includes('/testcases'))) {
    items.push({ text: route.query.library === 'dev_library' ? '用例执行' : '用例基线' })
    
    const projectId = route.params.projectId
    if (projectId) {
        // Try to find project in loaded list
        let project = projects.value.find(p => p.id == projectId)
        
        if (project) {
          items.push({ text: project.name })
          
          const versionId = route.query.version
          if (versionId && project.versions) {
            const version = project.versions.find(v => v.id == versionId)
            if (version) {
              items.push({ text: version.name })
            }
          }
        }
    }
  } else if (route.meta.apiGuideLanguage) {
    items.push({ text: routeNameMap.ApiIntegration }, { text: route.meta.apiGuideLanguage })
  } else {
     const name = routeNameMap[page.value.name]
     if (name) {
         items.push({ text: name })
     } else if (route.name && route.name !== 'Dashboard') {
         // Fallback for unknown routes, exclude Dashboard since it's Home
         items.push({ text: route.name })
     }
  }
  
  return items
})

const routeNameMap = {
  'Dashboard': '仪表盘',
  'Statistics': '数据统计',
  'TestCaseVersionList': '用例基线',
  'TestCaseExecution': '用例执行',
  'TaskAssignment': '用例执行',
  'TestCaseExecutionCenter': '用例执行',
  'ProjectTestCaseList': '用例列表', // Add mapping just in case breadcrumb logic falls through
  'TestCaseCreate': '创建用例',
  'TestCaseDetail': '用例详情',
  'TestCaseEdit': '编辑用例',
  'ProjectList': '项目管理',
  'VersionList': '版本管理',
  'CaseTypeList': '用例类型管理',
  'TestDeviceList': '测试设备管理',
  'DepartmentList': '部门列表',
  'UserList': '人员列表',
  'UserProfile': '个人中心',
  'NotificationSettings': '通知设置',
  'ExternalKeyList': 'API Key 管理',
  'ApplicationSkillList': skillLabels.application.title,
  'ScriptAssets': '自动化资产',
  'AutomationPlanList': '执行计划',
  'AutomationTaskList': '自动执行',
  'AutomationReportList': '测试报告',
  'ExecutionNodeList': '执行节点',
  'GitRepositories': 'Git 仓库管理',
  'AiModelList': 'AI 模型管理',
  'AiModelCreate': '添加 AI 模型',
  'AiModelEdit': '编辑 AI 模型',
  'AiSkillList': 'AI 技能管理',
  'AiSkillCreate': '添加 AI 技能',
  'AiSkillEdit': '编辑 AI 技能',
  'ApiIntegration': 'API文档',
  'McpIntegration': 'MCP文档',
  'RecycleBin': '回收站'
}

const handleCommand = (command) => {
  if (command === 'logout') {
    localStorage.removeItem('token')
    localStorage.removeItem('user_role')
    localStorage.removeItem('user_id')
    localStorage.removeItem('username')
    router.push('/login')
  } else if (command === 'profile') {
    router.push('/profile')
  }
}
</script>

<style scoped>
.app-wrapper {
  height: 100dvh;
  --current-color: #3b82f6;
  --navigation-ink: #34445b;
  --navigation-border: #e5eaf1;
}
.drawer-bg {
  position: fixed;
  inset: 0;
  z-index: 999;
  background: rgb(0 0 0 / 30%);
}
.main-container {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.header-left,
.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-left {
  min-width: 0;
}
.navbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 20px;
  z-index: 9;
  background: #fff;
  border-bottom: 1px solid var(--navigation-border);
}
.navbar :deep(.el-breadcrumb) {
  display: flex;
  align-items: center;
  min-width: 0;
}
.navbar :deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) {
  color: #172943;
  font-weight: 650;
}
.mobile .navbar :deep(.el-breadcrumb),
.mobile .username {
  display: none;
}
.el-dropdown-link,
.notification-badge {
  display: flex;
  align-items: center;
  height: 38px;
  border: 1px solid var(--navigation-border);
  border-radius: 10px;
  background: #fff;
  color: var(--navigation-ink);
  cursor: pointer;
}
.el-dropdown-link {
  gap: 8px;
  padding: 3px 8px 3px 4px;
}
.el-dropdown-link :deep(.el-avatar) {
  background: #eaf2ff;
  color: #3064a8;
}
.username {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}
.notification-badge {
  justify-content: center;
  width: 38px;
}
.notification-badge:hover,
.el-dropdown-link:hover {
  background: #f1f6fd;
}
.notification-badge:focus-visible,
.el-dropdown-link:focus-visible {
  outline: 2px solid #3b82f6;
  outline-offset: 2px;
}
.notification-badge .el-icon {
  display: flex;
  font-size: 18px;
}
.notification-badge .has-unread {
  color: #c63846;
}

.notification-list {
  max-height: 400px;
  overflow-y: auto;
}
.notification-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 12px 12px;
  border-bottom: 1px solid #ebeef5;
  margin-bottom: 8px;
  font-weight: bold;
}
.notification-item {
  padding: 12px;
  border-bottom: 1px solid #f0f2f5;
  cursor: pointer;
  transition: background-color 0.2s;
}
.notification-item:hover {
  background-color: #f5f7fa;
}
.notification-item.unread {
  background-color: #f0f9eb;
}
.notification-item.unread:hover {
  background-color: #e1f3d8;
}
.notification-title {
  font-size: 14px;
  margin-bottom: 4px;
  color: #303133;
}
.notification-time {
  font-size: 12px;
  color: #909399;
}
.empty-notification {
  text-align: center;
  padding: 20px 0;
  color: #909399;
}
.el-main {
  background-color: #f0f2f5;
  padding: 20px;
  overflow-y: auto;
}

</style>

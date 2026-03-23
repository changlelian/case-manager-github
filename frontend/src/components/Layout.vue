<template>
  <el-container class="layout-container">
    <el-aside :width="isCollapse ? '64px' : '220px'" class="aside">
      <div class="logo" :class="{ 'collapsed': isCollapse }">
        <el-icon class="logo-icon"><Platform /></el-icon>
        <span v-show="!isCollapse">测试管理平台</span>
      </div>
      <el-menu
        :default-active="activeMenu"
        class="el-menu-vertical"
        router
        :collapse="isCollapse"
        :collapse-transition="false"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409EFF"
      >
        <el-menu-item index="/dashboard">
          <el-icon><Odometer /></el-icon>
          <span>仪表盘</span>
        </el-menu-item>

        <el-menu-item index="/statistics" v-if="isAdmin || isManager">
          <el-icon><DataAnalysis /></el-icon>
          <span>数据统计</span>
        </el-menu-item>

        <el-menu-item index="/recycle-bin" v-if="isAdmin">
          <el-icon><Delete /></el-icon>
          <span>回收站</span>
        </el-menu-item>

        <el-menu-item index="/projects" v-if="isAdmin">
          <el-icon><Folder /></el-icon>
          <span>项目管理</span>
        </el-menu-item>

        <el-menu-item index="/versions" v-if="isAdmin">
          <el-icon><Platform /></el-icon>
          <span>版本管理</span>
        </el-menu-item>

        <el-sub-menu index="/testcases">
          <template #title>
            <el-icon><Document /></el-icon>
            <span>用例管理</span>
          </template>
          <el-sub-menu 
            v-for="project in projects" 
            :key="project.id" 
            :index="`/projects/${project.id}`"
          >
            <template #title>
              <el-icon><Folder /></el-icon>
              <span>{{ project.name }}</span>
            </template>
            <el-sub-menu :index="`/projects/${project.id}/dev_library`">
              <template #title>
                <el-icon><FolderOpened /></el-icon>
                <span>研发库</span>
              </template>
              <el-menu-item 
                v-for="version in getVersionsByCategory(project.versions, 'dev_library')" 
                :key="version.id"
                :index="`/projects/${project.id}/testcases?version=${version.id}&versionName=${project.name}-研发库-${version.name}`"
              >
                <span>{{ version.name }}</span>
              </el-menu-item>
            </el-sub-menu>
            <el-sub-menu :index="`/projects/${project.id}/case_library`">
              <template #title>
                <el-icon><FolderOpened /></el-icon>
                <span>测试库</span>
              </template>
              <el-menu-item 
                v-for="version in getVersionsByCategory(project.versions, 'case_library')" 
                :key="version.id"
                :index="`/projects/${project.id}/testcases?version=${version.id}&versionName=${project.name}-测试库-${version.name}`"
              >
                <span>{{ version.name }}</span>
              </el-menu-item>
            </el-sub-menu>
          </el-sub-menu>
        </el-sub-menu>

        <el-menu-item index="/departments" v-if="isAdmin">
          <el-icon><OfficeBuilding /></el-icon>
          <span>部门管理</span>
        </el-menu-item>

        <el-menu-item index="/users" v-if="isAdmin">
          <el-icon><User /></el-icon>
          <span>人员管理</span>
        </el-menu-item>

        <el-sub-menu index="/settings" v-if="isAdmin">
          <template #title>
            <el-icon><Setting /></el-icon>
            <span>系统设置</span>
          </template>
          <el-menu-item index="/settings/notification">
            <el-icon><Bell /></el-icon>
            <span>通知设置</span>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>
    </el-aside>
    
    <el-container>
      <el-header>
        <div class="header-left">
          <el-icon 
            class="collapse-btn" 
            @click="toggleCollapse"
          >
            <component :is="isCollapse ? Expand : Fold" />
          </el-icon>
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
              <div class="notification-badge">
                <el-badge :value="unreadCount" :hidden="unreadCount === 0" class="item">
                  <el-icon :class="{ 'has-unread': unreadCount > 0 }"><Bell /></el-icon>
                </el-badge>
              </div>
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
            <span class="el-dropdown-link">
              <el-avatar :size="32" icon="UserFilled" />
              <span class="username">{{ username }}</span>
              <el-icon class="el-icon--right"><arrow-down /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      
      <el-main>
        <router-view v-slot="{ Component }">
          <transition name="fade-transform" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Odometer, Folder, FolderOpened, Document, OfficeBuilding, User, ArrowDown, Platform, UserFilled, DataAnalysis, Fold, Expand, Delete, Setting, Bell } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import notificationApi from '@/api/notifications'
import { ElMessage } from 'element-plus'

const route = useRoute()
const router = useRouter()
const projects = ref([])
const username = ref(localStorage.getItem('username') || '用户')
const isCollapse = ref(false)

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

const toggleCollapse = () => {
  isCollapse.value = !isCollapse.value
}


const isAdmin = computed(() => {
  const role = localStorage.getItem('user_role')
  return role === 'admin'
})

const isManager = computed(() => {
  const role = localStorage.getItem('user_role')
  return role === 'manager'
})

const fetchProjects = async () => {
  try {
    // 获取所有项目用于显示在侧边栏
    const res = await getProjects({ page_size: 100 })
    projects.value = res.results || []
  } catch (error) {
    console.error('Failed to fetch projects for sidebar', error)
  }
}

const getVersionsByCategory = (versions, category) => {
  if (!versions) return []
  return versions.filter(v => v.category === category || (!v.category && category === 'case_library'))
}

// 监听路由变化，如果是在项目管理页面进行了操作，可能需要刷新侧边栏
watch(() => route.path, (newPath) => {
  if (newPath === '/projects' || newPath.startsWith('/projects')) {
    fetchProjects()
  }
})

onMounted(() => {
  fetchProjects()
  window.addEventListener('project-updated', fetchProjects)
  
  fetchUnreadCount()
  pollTimer = setInterval(fetchUnreadCount, 30000) // Poll every 30s
})

onUnmounted(() => {
  window.removeEventListener('project-updated', fetchProjects)
  if (pollTimer) clearInterval(pollTimer)
})

const activeMenu = computed(() => {
  // Highlights the menu item even when in sub-routes
  if (route.path.startsWith('/testcases') && !route.params.projectId) return '/testcases'
  return route.path
})

const breadcrumbs = computed(() => {
  const items = []
  
  if (route.name === 'ProjectTestCaseList' || (route.path.startsWith('/projects/') && route.path.includes('/testcases'))) {
    items.push({ text: '用例管理' })
    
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
  } else {
     const name = routeNameMap[route.name]
     if (name) {
         items.push({ text: name })
     } else if (route.name && route.name !== 'Dashboard') {
         // Fallback for unknown routes, exclude Dashboard since it's Home
         items.push({ text: route.name })
     }
  }
  
  return items
})

const currentRouteName = computed(() => route.name)


const routeNameMap = {
  'Dashboard': '仪表盘',
  'Statistics': '数据统计',
  'TestCaseList': '用例列表',
  'TaskAssignment': '任务分配与执行',
  'ProjectTestCaseList': '用例列表', // Add mapping just in case breadcrumb logic falls through
  'TestCaseCreate': '创建用例',
  'TestCaseEdit': '编辑用例',
  'ProjectList': '项目管理',
  'VersionList': '版本管理',
  'DepartmentList': '部门列表',
  'UserList': '人员列表',
  'UserProfile': '个人中心',
  'NotificationSettings': '通知设置',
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
.layout-container {
  height: 100vh;
}
.aside {
  background-color: #304156;
  color: #fff;
  transition: width 0.3s;
  box-shadow: 2px 0 6px rgba(0, 21, 41, 0.35);
  z-index: 10;
  display: flex;
  flex-direction: column;
}
.aside :deep(.el-menu-vertical:not(.el-menu--collapse)) {
  width: 220px;
}
.logo {
  height: 60px;
  line-height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: 600;
  color: #fff;
  background-color: #2b2f3a;
  overflow: hidden;
  white-space: nowrap;
  transition: all 0.3s;
}
.logo-icon {
  margin-right: 8px;
  font-size: 24px;
  color: #409EFF;
}
.logo.collapsed .logo-icon {
  margin-right: 0;
}
.el-menu {
  border-right: none;
  flex: 1;
}
.header-left {
  display: flex;
  align-items: center;
}
.collapse-btn {
  font-size: 20px;
  cursor: pointer;
  margin-right: 20px;
  color: #606266;
  transition: color 0.3s;
}
.collapse-btn:hover {
  color: #409EFF;
}
.el-header {
  background-color: #fff;
  border-bottom: 1px solid #e6e6e6;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  box-shadow: 0 1px 4px rgba(0, 21, 41, 0.08);
  z-index: 9;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 20px;
}
.el-dropdown-link {
  cursor: pointer;
  display: flex;
  align-items: center;
  color: #606266;
}
.username {
  margin-left: 8px;
  margin-right: 8px;
  font-weight: 500;
}

/* Notification Styles */
.notification-badge {
  cursor: pointer;
  padding: 0 8px;
  height: 100%;
  display: flex;
  align-items: center;
}
.notification-badge .el-icon {
  font-size: 20px;
  color: #606266;
}
.notification-badge .el-icon.has-unread {
  color: #F56C6C;
  animation: bell-shake 2s infinite;
}
@keyframes bell-shake {
  0% { transform: rotate(0); }
  10% { transform: rotate(15deg); }
  20% { transform: rotate(-10deg); }
  30% { transform: rotate(5deg); }
  40% { transform: rotate(-5deg); }
  50% { transform: rotate(0); }
  100% { transform: rotate(0); }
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

/* Transition animation */
.fade-transform-enter-active,
.fade-transform-leave-active {
  transition: all 0.3s;
}
.fade-transform-enter-from {
  opacity: 0;
  transform: translateX(-30px);
}
.fade-transform-leave-to {
  opacity: 0;
  transform: translateX(30px);
}
</style>

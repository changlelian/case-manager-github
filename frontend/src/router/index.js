import { createRouter, createWebHistory } from 'vue-router'
import { canAccessRoute } from './permissions'
import Layout from '../components/Layout.vue'
import Dashboard from '../views/Dashboard.vue'
import TestCaseList from '../views/testcases/TestCaseList.vue'
import TestCaseForm from '../views/testcases/TestCaseForm.vue'
import TestCaseDetail from '../views/testcases/TestCaseDetail.vue'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue') // Lazy load
  },
  {
    path: '/',
    component: Layout,
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: Dashboard
      },
      {
        path: 'testcases',
        name: 'TestCaseVersionList',
        component: () => import('../views/testcases/TestCaseVersionList.vue'),
        props: { library: 'case_library' }
      },
      {
        path: 'test-execution',
        name: 'TestCaseExecution',
        component: () => import('../views/testcases/TestCaseVersionList.vue'),
        props: { library: 'dev_library' }
      },
      {
        path: 'projects/:projectId/testcases',
        name: 'ProjectTestCaseList',
        component: TestCaseList,
        props: true
      },
      {
        path: 'projects/:projectId/assignment',
        name: 'TaskAssignment',
        component: () => import('../views/testcases/TaskAssignment.vue'),
        props: true,
        meta: { roles: ['admin', 'manager'] }
      },
      {
        path: 'projects/:projectId/execution',
        name: 'TestCaseExecutionCenter',
        component: () => import('../views/testcases/TaskAssignment.vue'),
        props: true,
        meta: { roles: ['admin', 'manager'] }
      },
      {
        path: 'testcases/create',
        name: 'TestCaseCreate',
        component: TestCaseForm
      },
      {
        path: 'testcases/:id/edit',
        name: 'TestCaseEdit',
        component: TestCaseForm
      },
      {
        path: 'testcases/:id',
        name: 'TestCaseDetail',
        component: TestCaseDetail
      },
      // Placeholders for other modules
      {
        path: 'projects',
        name: 'ProjectList',
        component: () => import('../views/projects/ProjectList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'versions',
        name: 'VersionList',
        component: () => import('../views/projects/VersionList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'case-types',
        name: 'CaseTypeList',
        component: () => import('../views/projects/CaseTypeList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'departments',
        name: 'DepartmentList',
        component: () => import('../views/orgs/DepartmentList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'users',
        name: 'UserList',
        component: () => import('../views/users/UserList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'statistics',
        name: 'Statistics',
        component: () => import('../views/admin/Statistics.vue'),
        meta: { roles: ['admin', 'manager'] }
      },
      {
        path: 'integrations/api',
        name: 'ApiIntegration',
        component: () => import('../views/integrations/IntegrationGuide.vue'),
        props: { channel: 'api' }
      },
      {
        path: 'integrations/mcp',
        name: 'McpIntegration',
        component: () => import('../views/integrations/IntegrationGuide.vue'),
        props: { channel: 'mcp' }
      },
      {
        path: 'recycle-bin',
        name: 'RecycleBin',
        component: () => import('../views/admin/RecycleBin.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'profile',
        name: 'UserProfile',
        component: () => import('../views/users/UserProfile.vue')
      },
      {
        path: 'settings/notification',
        name: 'NotificationSettings',
        component: () => import('../views/system/NotificationSettings.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-models',
        name: 'AiModelList',
        component: () => import('../views/system/AiModelList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-models/new',
        name: 'AiModelCreate',
        component: () => import('../views/system/AiModelForm.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-models/:id',
        name: 'AiModelEdit',
        component: () => import('../views/system/AiModelForm.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-skills',
        name: 'AiSkillList',
        component: () => import('../views/system/AiSkillList.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-skills/new',
        name: 'AiSkillCreate',
        component: () => import('../views/system/AiSkillForm.vue'),
        meta: { requiresAdmin: true }
      },
      {
        path: 'settings/ai-skills/:slug',
        name: 'AiSkillEdit',
        component: () => import('../views/system/AiSkillForm.vue'),
        meta: { requiresAdmin: true }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('token')
  const role = localStorage.getItem('user_role')

  if (to.name !== 'Login' && !token) {
    next({ name: 'Login' })
  } else if (!canAccessRoute(to.meta, role)) {
    next({ name: 'Dashboard' })
  } else {
    next()
  }
})

export default router

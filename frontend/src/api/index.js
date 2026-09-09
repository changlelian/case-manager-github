import axios from 'axios'
import { shouldHandleUnauthorizedResponse } from './authErrorPolicy.js'

const api = axios.create({
  baseURL: '/api/',
  timeout: 10000,
})

// Request interceptor for adding token
api.interceptors.request.use(
  config => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  error => {
    return Promise.reject(error)
  }
)

import { ElMessage } from 'element-plus'

export const handleUnauthorizedResponse = (error, {
  storage = localStorage,
  notify = ElMessage.error,
  schedule = (callback, delay) => setTimeout(callback, delay),
  getPathname = () => window.location.pathname,
  redirectToLogin = () => { window.location.href = '/login' },
} = {}) => {
  if (!shouldHandleUnauthorizedResponse(error)) return false

  storage.removeItem('token')
  storage.removeItem('user_role')
  storage.removeItem('user_id')

  const errorCode = error.response?.data?.code
  if (errorCode === 'token_not_valid_single_session') {
    notify('您已在别处登录，当前会话已失效')
  } else {
    notify('登录已过期，请重新登录')
  }

  schedule(() => {
    if (getPathname() !== '/login') redirectToLogin()
  }, 1500)
  return true
}

// Response interceptor for handling errors
api.interceptors.response.use(
  response => {
    return response.data
  },
  error => {
    handleUnauthorizedResponse(error)
    return Promise.reject(error)
  }
)

export default api

import api from './index'

export default {
  // Get notifications list
  getList(params) {
    return api.get('notifications/', { params })
  },
  
  // Get unread count
  getUnreadCount() {
    return api.get('notifications/unread_count/')
  },
  
  // Mark single as read
  markRead(id) {
    return api.post(`notifications/${id}/mark_read/`)
  },
  
  // Mark all as read
  markAllRead() {
    return api.post('notifications/mark_all_read/')
  }
}

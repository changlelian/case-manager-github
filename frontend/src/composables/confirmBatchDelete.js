import { ElMessageBox } from 'element-plus'

export async function confirmBatchDelete({ label, count, message, title = '批量删除' + label, remove }) {
  let request
  await ElMessageBox.confirm(message, title, {
    type: 'warning',
    confirmButtonText: '确认删除',
    cancelButtonText: '取消',
    confirmButtonClass: 'el-button--danger',
    showClose: false,
    closeOnHashChange: false,
    beforeClose(action, box, done) {
      if (request) return
      if (action !== 'confirm') return done()

      box.title = `正在删除 ${count} 条${label}`
      box.type = ''
      box.showCancelButton = false
      box.confirmButtonLoading = true
      box.confirmButtonText = '删除中…'
      const started = Date.now()
      const updateTime = () => {
        box.message = `已等待 ${Math.floor((Date.now() - started) / 1000)} 秒，请稍候。`
      }
      updateTime()
      const timer = setInterval(updateTime, 1000)
      const finish = () => {
        clearInterval(timer)
        // 等待期间按 Esc 或点击遮罩会改变弹框的 action，但请求已经提交。
        box.action = 'confirm'
        done()
      }
      request = Promise.resolve().then(remove)
      request.then(finish, finish)
    },
  })
  return request
}

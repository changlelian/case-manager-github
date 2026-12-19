import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { batchDeleteAutomationTasks, cancelAutomationTask, deleteAutomationTask } from '@/api/automationTasks'
import { confirmBatchDelete } from '@/composables/confirmBatchDelete'

export const canDelete = row => ['completed', 'cancelled', 'interrupted'].includes(row.status)

export function errorText(error, fallback) {
  const data = error.response?.data
  return data && typeof data === 'object' ? Object.values(data).flat().join('、') : fallback
}

export function useTaskActions(onChange) {
  const changing = ref(false)

  async function deleteResults(rows, batch = false) {
    if (changing.value || !rows.length || !rows.every(canDelete)) return
    const ids = rows.map(row => row.id)
    const target = batch ? `选中的 ${ids.length} 条执行记录` : `「${rows[0].name}」的执行记录（#${ids[0]}）`
    changing.value = true
    try {
      const message = `确定永久删除${target}？测试报告、执行日志和截图将一并删除，无法恢复。执行计划和原用例会保留。`
      if (batch) {
        await confirmBatchDelete({
          title: '批量删除执行结果', label: '执行记录', count: ids.length, message,
          remove: () => batchDeleteAutomationTasks(ids),
        })
      } else {
        await ElMessageBox.confirm(message, '删除执行结果',
          { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' })
        await deleteAutomationTask(ids[0])
      }
      ElMessage.success(`已删除 ${ids.length} 条执行记录`)
      await onChange(ids)
    } catch (error) {
      if (error === 'cancel' || error === 'close') return
      ElMessage.error(errorText(error, '删除执行结果失败'))
      if ([404, 409].includes(error.response?.status)) await onChange()
    } finally {
      changing.value = false
    }
  }

  async function cancelTask(row) {
    const running = row.status === 'running'
    const title = running ? '停止任务' : '取消任务'
    changing.value = true
    try {
      await ElMessageBox.confirm(`确定${running ? '停止' : '取消'}「${row.node_name}」上的任务「${row.name}」？当前任务的剩余用例将不再执行，其他节点不受影响。`,
        title, { type: 'warning', confirmButtonText: title, cancelButtonText: '返回', confirmButtonClass: 'el-button--danger' })
      const result = await cancelAutomationTask(row.id)
      if (result.status === 'cancelling') ElMessage.success('停止请求已发送，等待节点确认')
      else if (result.status === 'cancelled') ElMessage.success('任务已取消')
      else ElMessage.info('任务已结束')
      await onChange()
    } catch (error) {
      if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, title + '失败'))
    } finally {
      changing.value = false
    }
  }

  return { changing, cancelTask, deleteResults }
}

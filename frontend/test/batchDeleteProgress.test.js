import test from 'node:test'
import assert from 'node:assert/strict'
import { ElMessageBox } from 'element-plus'
import { confirmBatchDelete } from '../src/composables/confirmBatchDelete.js'

function openDialog(t, remove) {
  t.mock.timers.enable({ apis: ['Date', 'setInterval'] })
  const box = {}
  const dialog = Promise.withResolvers()
  t.mock.method(ElMessageBox, 'confirm', (message, title, options) => {
    Object.assign(box, options, { message, title })
    return dialog.promise
  })
  const result = confirmBatchDelete({ label: '测试用例', count: 3, message: '确定删除？', remove })
  function click(action) {
    box.action = action
    box.beforeClose(action, box, () => {
      if (box.action === 'confirm') dialog.resolve()
      else dialog.reject(box.action)
    })
  }
  return { box, click, result }
}

test('cancelling before confirmation sends no delete request', async t => {
  const remove = t.mock.fn()
  const { box, click, result } = openDialog(t, remove)
  click('cancel')
  await assert.rejects(result, error => error === 'cancel')
  t.mock.timers.tick(2000)
  assert.equal(box.message, '确定删除？')
  assert.equal(remove.mock.callCount(), 0)
})

test('one batch request stays visible until completion and stops timing afterwards', async t => {
  const response = Promise.withResolvers()
  const remove = t.mock.fn(() => response.promise)
  const { box, click, result } = openDialog(t, remove)
  click('confirm')
  click('confirm')
  click('cancel')
  await Promise.resolve()
  assert.equal(remove.mock.callCount(), 1)
  assert.equal(box.confirmButtonLoading, true)
  assert.equal(box.showCancelButton, false)
  assert.match(box.title, /3 条测试用例/)
  t.mock.timers.tick(3000)
  assert.match(box.message, /已等待 3 秒/)
  response.resolve({ deleted: 2 })
  assert.deepEqual(await result, { deleted: 2 })
  t.mock.timers.tick(1000)
  assert.match(box.message, /已等待 3 秒/)
})

test('a failed batch request stops timing and returns the original error', async t => {
  const failure = new Error('timeout')
  const { box, click, result } = openDialog(t, async () => { throw failure })
  click('confirm')
  await assert.rejects(result, error => error === failure)
  t.mock.timers.tick(2000)
  assert.match(box.message, /已等待 0 秒/)
})

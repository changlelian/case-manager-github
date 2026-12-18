import { withPageContext } from './skill-context.mjs'

const expected = '保留本条用例需要的页面，消除影响开始的遮挡。'
const goal = [
  '根据当前画面、用例背景和已发布的 Skill 恢复本条用例的起始页面。页面已适合开始时直接完成。',
  '保留本条用例需要的弹窗和菜单。若有遗留遮挡，按控件的实际作用消除遮挡，例如关闭上层提示并保留下层表单。必要时通过应用内导航返回起始视图。',
  '达到目标即停止，不提前执行前置条件和正式步骤。若恢复会丢弃未保存的修改或触发业务操作，停止并说明原因。',
].join('\n')

export async function recoverPage({ agent, device, item, signal, record, onPreparation, checkControl }) {
  const { max_actions: limit, timeout_seconds: seconds } = item.policy.page_recovery
  if (!Number.isInteger(limit) || limit < 1 || limit > 3 || !Number.isInteger(seconds) || seconds < 1 || seconds > 90) {
    throw new Error('页面恢复次数或时限无效。')
  }
  const deadline = AbortSignal.timeout(seconds * 1000)
  const stop = new AbortController()
  const active = AbortSignal.any([signal, deadline, stop.signal])
  let actions = 0
  const checkTarget = async () => {
    active.throwIfAborted()
    if (item.native.android) await device.guardApp()
    else await device.checkWindow()
    active.throwIfAborted()
  }

  // Midscene owns the entire interaction. The runner only enforces task control,
  // the application boundary and the recovery budget, without inspecting targets.
  const beforeDispatch = async () => {
    await checkControl?.()
    await checkTarget()
    if (actions >= limit) stop.abort(new Error('已达到页面恢复操作上限，未开始正式步骤。'))
    active.throwIfAborted()
    actions++
  }
  onPreparation?.(active)
  try {
    await checkTarget()
    device.beforeDispatch = beforeDispatch
    await withPageContext(agent, item, () => agent.aiAct(goal, { abortSignal: active }))
    await checkTarget()
  } catch (error) {
    signal.throwIfAborted()
    const reason = deadline.aborted ? '已达到页面恢复时限。' : (stop.signal.reason ?? error).message
    const actual = '页面恢复未完成，操作已暂停。' + reason
    await record({ step: '页面恢复 · 阻塞', outcome: 'blocked', expected, actual })
    return { passed: false, outcome: 'blocked', expected, actual, unsettled: true }
  } finally {
    if (device.beforeDispatch === beforeDispatch) delete device.beforeDispatch
    onPreparation?.(undefined)
  }
  const actual = actions ? `Midscene 已完成页面恢复，共操作 ${actions} 次。` : '保留当前页面，无需恢复操作。'
  await record({ step: '页面恢复 · aiAct', outcome: 'passed', expected, actual })
}

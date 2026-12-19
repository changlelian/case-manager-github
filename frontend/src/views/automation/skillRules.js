export const listLabels = { off: '关闭列表操作', read: '列表只读查找', select: '按用例查找和选择列表项' }
export const verificationLabels = { auto: '跟随执行器', final: '最终验证', step: '逐步验证' }
export const recoveryLabels = { inherit: '沿用其他层级，默认保留现场', preserve: '保留现场', cancel_empty: '允许取消本用例打开的空白表单' }

export const desktopFields = [
  { key: 'ready_condition', title: '执行前检查', placeholder: '仅检查应用是否就绪，如主界面已加载。需要自动准备的状态请写在用例的前置条件中。' },
  { key: 'forbidden_actions', title: '禁止操作', placeholder: '例如，禁止删除或覆盖已有工件库，禁止切换到其他设备。' },
  { key: 'completion_condition', title: '结束检查', placeholder: '例如，创建窗口已关闭，列表中能看到新建的工件库。' },
]

export function verificationMode(rules) {
  if (rules?.verification === 'step') return 'step'
  return rules?.verification === 'final' || rules?.check_preconditions || rules?.preparation_mode || rules?.prepare_sensor || rules?.reuse_sensor_ip || rules?.sensor_setup
    || ['preserve', 'cancel_empty'].includes(rules?.failure_recovery)
    || desktopFields.some(({ key }) => rules?.[key]?.length) ? 'final' : 'auto'
}

export function sensorMode(rules) {
  if (rules?.preparation_mode) return rules.preparation_mode
  return rules?.prepare_sensor ? 'skill' : rules?.reuse_sensor_ip ? 'legacy' : 'check'
}

export function skillDraft(editor, projectId) {
  const platform = editor.kind === 'platform'
  const rules = { ...editor.rules }
  if (editor.kind !== 'overview') {
    delete rules.reuse_sensor_ip
    delete rules.prepare_sensor
    delete rules.preparation_mode
  } else if (editor.sensorMode && editor.sensorMode !== 'legacy') {
    delete rules.prepare_sensor
    rules.preparation_mode = editor.sensorMode
    rules.reuse_sensor_ip = editor.sensorMode === 'skill' ? rules.reuse_sensor_ip?.trim() || '' : ''
  }
  return {
    project: platform ? null : projectId,
    library: platform ? '' : editor.library,
    software_version: platform ? '' : editor.software_version.trim(),
    module: editor.kind === 'module' ? editor.module : '',
    kind: editor.kind,
    name: editor.name.trim(),
    body: editor.body.trim(),
    rules,
  }
}

export function skillTemplate(kind, module) {
  if (kind === 'platform') return [
    '## 通用执行规则', '说明所有项目都需要遵守的操作约定。',
    '## 结果核对', '说明判断通过或失败时需要保留的证据。',
    '## 异常处理', '说明界面异常或目标不明确时应如何处理。',
  ].join('\n\n')
  if (kind === 'overview') return [
    '## 软件与环境', '说明被测软件、版本标识、连接环境和状态提示。',
    '## 界面导航', '列出主要页面、菜单入口和常用控件。',
    '## 通用约定', '说明如何识别成功、异常和需人工确认的状态。',
  ].join('\n\n')
  return [
    `## ${module || '模块'}入口`, '说明从主界面进入模块的路径和界面特征。',
    '## 操作约定', '说明如何定位控件、填写用例给出的数据。只执行用例指定的步骤。',
    '## 结果核对', '说明从哪个窗口、字段或提示读取实际值，与用例预期逐项核对。',
    '## 异常处理', '遇到未知弹窗、数据冲突或无法识别的状态时停止并记录现场。',
  ].join('\n\n')
}

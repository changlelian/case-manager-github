export const skillLabels = {
  application: {
    title: '应用skill',
    help: '用例库固定为「用例执行」。按项目和版本管理自动化测试说明，发布后执行器会根据用例加载匹配的内容。',
  },
  all: {
    title: '全部skill',
    help: '汇总平台执行规则和当前筛选范围内的应用概览、模块技能，包含草稿和已发布项。',
  },
  platform: {
    title: '平台执行规则skill',
    help: '',
  },
  overview: {
    title: '应用概览skill',
    help: '为同一版本的所有模块提供通用说明，例如软件主界面、菜单入口和连接状态。可按需编写一次，供各模块复用。',
  },
  module: {
    title: '模块skill',
    help: '说明指定模块怎么操作、有哪些限制、如何核对结果。例如新建工件库后，检查列表中是否出现新名称。每个执行模块至少需要一项已发布的模块skill。',
  },
}

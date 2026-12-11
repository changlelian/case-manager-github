import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const readmePath = fileURLToPath(new URL('../../readme.md', import.meta.url))

test('documents the current package release while retaining prior history', () => {
  const readme = readFileSync(readmePath, 'utf8')
  const { version } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'))
  assert.ok(readme.includes(`当前版本：**v${version}**`))
  assert.ok(readme.includes(`### v${version}（`))

  ;[
    '## 更新说明',
    '### v3.2.0（2026-11-18）',
    'MCP Server',
    '平均分配',
    '执行方式',
    'N/A 计入已处理数量',
    '### v3.1.1（2026-11-11）',
    '导出为 Excel 或 CSV',
    '第一列包含与用例列表一致的 ID',
    '### v3.1.0（2026-11-07）',
    '用例任务分配',
    '按模块分配',
    '自定义分配',
    '跨模块、跨页',
    '确认重置',
    '### v3.1.0（2026-11-05）',
    '外部测试用例只读 API',
    '成员执行情况',
    '点击用例标题',
    '### v3.0.1（2026-09-23）',
    '项目级用例类型管理',
    '### v3.0.0（2026-09-10）',
    '小奥 AI 助手',
    '只读测试数据查询',
    '模型与 Skill 管理',
    '### v2.1.0（2026-09-02）',
    '用例库与版本管理',
    '导入与批量维护',
    '工作台与使用体验',
    '品牌与通知',
    '飞书',
    '用例基线',
    '用例执行',
  ].forEach(item => assert.ok(readme.includes(item), `missing release note: ${item}`))
})

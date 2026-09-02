import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const readmePath = fileURLToPath(new URL('../../README.md', import.meta.url))

test('documents the complete v2.1.0 release in the project README', () => {
  const readme = readFileSync(readmePath, 'utf8')

  ;[
    '## 更新说明',
    '### v2.1.0（2026-09-02）',
    '用例库与版本管理',
    '导入与批量维护',
    '工作台与使用体验',
    '品牌与通知',
    '飞书',
    '用例基线',
    '用例执行',
  ].forEach(item => assert.match(readme, new RegExp(item)))
})

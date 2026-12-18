import test from 'node:test'
import assert from 'node:assert/strict'
import { gunzipSync } from 'node:zlib'
import sharp from 'sharp'
import { Agent, parseDumpScript } from '@midscene/core'
import { reportHTMLContent } from '@midscene/core/utils'
import { platformModelOptions } from './platform-model.mjs'
import { caseReporter, joinAttempts } from './report.mjs'
import { applySkillContext } from './skill-context.mjs'

test('packing failure is handled before slow report cleanup and the next dump works', async () => {
  let resets = 0
  const take = caseReporter({
    dump: { executions: [{}] },
    // Force pack to reject immediately without allocating an oversized report.
    dumpDataString: () => resets ? '{"next":true}' : undefined,
    async resetDump() {
      await new Promise(resolve => setImmediate(resolve))
      resets++
    },
  })
  await assert.rejects(take(), { code: 'ERR_INVALID_ARG_TYPE' })
  assert.equal(resets, 1)
  assert.deepEqual(JSON.parse(gunzipSync(await take())), { next: true })
  assert.equal(resets, 2)
})

test('Midscene serializes screenshots before teardown and resets between cases', async t => {
  const agent = new Agent({ interfaceType: 'test', actionSpace: () => [], destroy: async () => {} }, {
    ...platformModelOptions({ name: 'test', family: 'qwen3', timeout_seconds: 5 }),
    generateReport: false,
  })
  t.after(() => agent.destroy())
  const take = caseReporter(agent)
  const item = { module: '列表', skills: [{ kind: 'module', body: '列表说明' }] }
  assert.equal(applySkillContext(agent, '客户端', false, item), '首次加载')
  const pixel = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
  for (const title of ['第一条用例', '第二条用例']) {
    await agent.recordToReport(title, { screenshotBase64: pixel })
    const raw = gunzipSync(await take()).toString('utf8')
    const report = JSON.parse(raw)
    assert.equal(report.executions.length, 1)
    assert.equal(report.executions[0].name, 'Log - ' + title)
    assert.equal(report.executions[0].tasks[0].recorder[0].screenshot.base64, pixel)
    assert.deepEqual(JSON.parse(parseDumpScript(reportHTMLContent(raw))), report)
    assert.equal(await take(), null)
    assert.equal(applySkillContext(agent, '客户端', false, item), '复用')
    assert.match(agent.userContexts.default, /列表说明/)
  }
  const jpeg = await sharp(Buffer.from(pixel.split(',')[1], 'base64')).jpeg().toBuffer()
  const blocked = JSON.parse(gunzipSync(await take({ outcome: 'blocked', actual: '无法进入列表' }, jpeg)))
  assert.match(blocked.executions.at(-1).name, /用例结果 · 阻塞/)
  assert.equal(blocked.executions.at(-1).tasks[0].status, 'cancelled')
  const first = await take({ outcome: 'failed', actual: '首次失败' }, jpeg)
  const retryImage = await sharp({ create: { width: 8, height: 8, channels: 3, background: 'blue' } }).jpeg().toBuffer()
  const last = await take({ outcome: 'passed', actual: '再次通过' }, retryImage)
  const merged = gunzipSync(await joinAttempts(first, last)).toString('utf8')
  const replay = JSON.parse(parseDumpScript(reportHTMLContent(merged)))
  assert.deepEqual(replay.executions.map(e => e.tasks[0].status), ['failed', 'finished'])
  assert.deepEqual(replay.executions.map(e => e.tasks[0].recorder[0].screenshot.base64),
    [jpeg, retryImage].map(image => 'data:image/jpeg;base64,' + image.toString('base64')))
})

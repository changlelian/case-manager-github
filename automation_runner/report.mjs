import { gzip } from 'node:zlib'
import { promisify } from 'node:util'

const compress = promisify(gzip)
const labels = { passed: '通过', failed: '失败', uncertain: '无法确认', blocked: '阻塞', error: '执行异常', stopped: '已停止' }

// Upload the SDK's in-memory report independently of its default local HTML
// output, with images embedded so the server needs no node paths.
export function caseReporter(agent) {
  return async (result, image) => {
    try {
      if (result && image?.length) {
        await agent.recordToReport('用例结果 · ' + labels[result.outcome], {
          content: result.actual,
          screenshots: [{ base64: 'data:image/jpeg;base64,' + image.toString('base64'), description: '用例结果' }],
        })
        // Mark only the appended platform verdict, preserving all SDK actions.
        const summary = agent.dump.executions.at(-1).tasks[0]
        if (result.outcome === 'blocked') summary.status = 'cancelled'
        if (['failed', 'uncertain', 'error'].includes(result.outcome)) {
          summary.status = 'failed'
          summary.errorMessage = result.actual
        }
      }
      if (!agent.dump.executions.length) return null
      const json = agent.dumpDataString({ inlineScreenshots: true })
      if (Buffer.byteLength(json) > 96 * 1024 * 1024) throw new Error('报告超过 96 MB')
      const data = await compress(json)
      if (data.length > 32 * 1024 * 1024) throw new Error('压缩后的报告超过 32 MB')
      return data
    } finally {
      await agent.resetDump()
    }
  }
}

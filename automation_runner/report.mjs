import { gzip, gunzip } from 'node:zlib'
import { promisify } from 'node:util'

const compress = promisify(gzip)
const decompress = promisify(gunzip)
const labels = { passed: '通过', failed: '失败', uncertain: '无法确认', blocked: '阻塞', error: '执行异常', stopped: '已停止' }

async function pack(json) {
  if (Buffer.byteLength(json) > 96 * 1024 * 1024) throw new Error('报告超过 96 MB')
  const data = await compress(json)
  if (data.length > 32 * 1024 * 1024) throw new Error('压缩后的报告超过 32 MB')
  return data
}

// The platform stores one report per case. Merge the two independent Agent
// dumps before uploading so the first attempt cannot overwrite the last.
export async function joinAttempts(first, last) {
  if (!first || !last) return first || last
  const read = async data => JSON.parse(await decompress(data, { maxOutputLength: 96 * 1024 * 1024 }))
  const previous = await read(first)
  const final = await read(last)
  for (const exec of previous.executions) exec.name = '首次 · ' + exec.name
  for (const exec of final.executions) exec.name = '重试 · ' + exec.name
  final.executions = [...previous.executions, ...final.executions]
  return pack(JSON.stringify(final))
}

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
      // Observe compression failures before the asynchronous reset in finally.
      return await pack(json)
    } finally {
      await agent.resetDump()
    }
  }
}

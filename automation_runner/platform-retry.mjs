import { setTimeout as sleep } from 'node:timers/promises'

const transient = new Set([
  'UND_ERR_SOCKET', 'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT', 'UND_ERR_BODY_TIMEOUT',
  'ECONNRESET', 'ECONNREFUSED', 'ETIMEDOUT', 'EPIPE', 'EAI_AGAIN', 'EHOSTUNREACH', 'ENETUNREACH',
])

function transportCode(error) {
  if (error.status) return [408, 502, 503, 504].includes(error.status) ? 'HTTP ' + error.status : ''
  if (error.name === 'TimeoutError') return '请求超时'
  const code = error.cause?.code ?? error.code
  return transient.has(code) ? code : ''
}

// Only wrap repeatable HTTP exchanges. Never wrap a UI action, a task claim or a ticket exchange.
export async function retryPlatform(label, send, { signal, retries = 2, onRecovered, beforeRetry, previous } = {}) {
  // Midscene may invoke us again for the same inference. Count that as a
  // retry too, without opening another round of transport retries.
  const prior = previous?.transportAttempts ?? 0
  let code = previous?.transportCode
  for (let attempt = 0; ; attempt++) {
    signal?.throwIfAborted()
    if (attempt) {
      await beforeRetry?.()
      signal?.throwIfAborted()
    }
    try {
      const result = await send()
      signal?.throwIfAborted()
      if (attempt + prior) {
        const message = `${label}连接已恢复（${code}），已重试 ${attempt + prior} 次。`
        console.info(message)
        onRecovered?.(message)
      }
      return result
    } catch (error) {
      signal?.throwIfAborted()
      code = transportCode(error)
      if (!code) throw error
      if (prior || attempt >= retries) {
        const failure = new Error(`${label}连接失败（${code}），已重试 ${attempt + prior} 次。请检查执行器到平台的网络和反向代理。`)
        throw Object.assign(failure, { transportCode: code, transportAttempts: attempt + prior + 1 })
      }
      const delay = attempt ? 2000 : 750
      console.warn(`${label}连接异常（${code}），${delay} ms 后重试 ${attempt + 1}/${retries}。`)
      try { await sleep(delay, undefined, { signal }) }
      catch (abort) { throw signal?.reason ?? abort }
    }
  }
}

import { setTimeout as sleep } from 'node:timers/promises'

const transient = new Set([
  'UND_ERR_SOCKET', 'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT', 'UND_ERR_BODY_TIMEOUT',
  'ECONNRESET', 'ECONNREFUSED', 'ETIMEDOUT', 'EPIPE', 'EAI_AGAIN', 'EHOSTUNREACH', 'ENETUNREACH',
])

export function transportCode(error) {
  if (error.status) return [408, 502, 503, 504].includes(error.status) ? 'HTTP ' + error.status : ''
  if (error.name === 'TimeoutError') return '请求超时'
  const code = error.cause?.code ?? error.code
  return transient.has(code) ? code : ''
}

// Only wrap repeatable HTTP exchanges. Never wrap a UI action, a task claim or a ticket exchange.
export async function retryPlatform(label, send, {
  signal, retries = 2, onRecovered, beforeRetry, onRetry, classify = transportCode,
} = {}) {
  let code
  for (let attempt = 0; ; attempt++) {
    signal?.throwIfAborted()
    if (attempt) {
      await beforeRetry?.()
      signal?.throwIfAborted()
    }
    try {
      const result = await send()
      signal?.throwIfAborted()
      if (attempt) {
        const message = `${label}连接已恢复（${code}），已重试 ${attempt} 次。`
        console.info(message)
        onRecovered?.(message)
      }
      return result
    } catch (error) {
      signal?.throwIfAborted()
      code = classify(error)
      if (!code) throw error
      if (attempt >= retries) {
        const failure = new Error(`${label}连接失败（${code}），已重试 ${attempt} 次。请检查执行器到平台的网络和反向代理。`)
        throw Object.assign(failure, { transportCode: code })
      }
      const delay = attempt ? Math.min(30000, 2000 * 2 ** (attempt - 1)) : 750
      const message = `${label}连接异常（${code}），${delay / 1000} 秒后第 ${attempt + 1} 次重试。`
      console.warn(message)
      if (attempt === 0 || (attempt + 1) % 5 === 0) await onRetry?.(message)
      try { await sleep(delay, undefined, { signal }) }
      catch (abort) { throw signal?.reason ?? abort }
    }
  }
}

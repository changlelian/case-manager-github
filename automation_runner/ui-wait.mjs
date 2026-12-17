import { setTimeout as sleep } from 'node:timers/promises'

// Only read state here. Dispatch must stay outside the polling loop.
export async function waitForUi(signal, ready) {
  const deadline = performance.now() + 5000
  for (;;) {
    signal.throwIfAborted()
    const matched = await ready()
    signal.throwIfAborted()
    if (matched) return true
    const remaining = deadline - performance.now()
    if (remaining <= 0) return false
    try {
      await sleep(Math.min(200, Math.ceil(remaining)), undefined, { signal })
    } catch (error) {
      signal.throwIfAborted()
      throw error
    }
  }
}

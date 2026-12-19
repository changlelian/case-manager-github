import { onActivated, onBeforeUnmount, onDeactivated, onMounted } from 'vue'

// Poll only the visible route. Resume immediately, without stacking requests.
export function useVisiblePoll(ms, refresh) {
  let timer
  let pending = false
  let active = false
  let resumePending = false

  async function tick(resumed = false) {
    if (!active || document.hidden) return
    if (pending) {
      if (resumed) resumePending = true
      return
    }
    pending = true
    try {
      await refresh(resumed)
    } finally {
      pending = false
      if (resumePending) {
        resumePending = false
        tick(true)
      }
    }
  }

  function visibility() {
    clearInterval(timer)
    if (!document.hidden && active) {
      timer = setInterval(tick, ms)
      tick(true)
    }
  }

  function suspend() {
    active = false
    clearInterval(timer)
    document.removeEventListener('visibilitychange', visibility)
  }

  function start() {
    if (active) return
    active = true
    document.addEventListener('visibilitychange', visibility)
    visibility()
  }

  onMounted(start)
  onActivated(start)
  onDeactivated(suspend)
  onBeforeUnmount(suspend)
}

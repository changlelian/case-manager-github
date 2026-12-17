import { spawn } from 'node:child_process'
import { existsSync, watch } from 'node:fs'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

export function isRunnerInput(relative) {
  if (relative.endsWith('.test.mjs')) return false
  return /^(?:package(?:-lock)?\.json|[^/]+\.(?:mjs|cs|html)|desktop\/(?:[^/]+\.(?:mjs|cjs|html|css|js|png)|build\.py|verify\.py|launcher\/[^/]+\.go))$/.test(relative)
}

function ensurePackages(root) {
  return new Promise((resolve, reject) => {
    const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
    const child = spawn(python, ['desktop/build.py', '--ensure'], {
      cwd: root, stdio: 'inherit', windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    })
    child.on('error', reject)
    child.on('close', code => code === 0 ? resolve() : reject(new Error('执行器打包失败，退出码 ' + code)))
  })
}

export function runnerBuild(frontend, build = ensurePackages) {
  const root = path.resolve(frontend, '../automation_runner')
  const cache = process.env.AUTOMATION_RUNNER_CACHE || path.join(root, 'build')
  // Only build on a local packaging machine. A frontend-only deployment needs no Go toolchain.
  if (process.env.AUTOMATION_RUNNER_BUILD === '0' || !existsSync(path.join(root, 'desktop/build.py')) ||
      (process.env.AUTOMATION_RUNNER_BUILD !== '1' && !existsSync(cache))) return

  return {
    name: 'local-runner-build',
    async configResolved(config) {
      if (config.command === 'build') await build(root)
    },
    configureServer(server) {
      let timer, running, changed, closed, failed
      async function run() {
        if (running || closed) return
        running = true
        changed = false
        try {
          await build(root)
          failed = false
        } catch (error) {
          failed = true
          server.config.logger.error('[执行器] ' + error.message)
        } finally {
          running = false
          if (changed && !closed) schedule()
        }
      }
      function schedule() {
        changed = true
        clearTimeout(timer)
        timer = setTimeout(run, 800)
      }
      const watchers = ['', 'desktop', 'desktop/launcher', '../frontend/public'].map(folder =>
        watch(path.join(root, folder), { persistent: false }, (_, file) => {
          if (!file || (folder === '../frontend/public' ? file === 'favicon-aotai.png'
            : isRunnerInput(path.posix.join(folder, file)))) schedule()
        }))
      server.httpServer?.once('close', () => {
        closed = true
        clearTimeout(timer)
        watchers.forEach(watcher => watcher.close())
      })
      server.middlewares.use(async (req, res, next) => {
        if (req.method !== 'POST' || !/^\/api\/automation\/execution-nodes\/\d+\/prepare-download\/$/.test(req.url)) {
          return next()
        }
        // A click immediately after saving should wait for the new files, not serve the old ones.
        const deadline = Date.now() + 30000
        while ((changed || running) && Date.now() < deadline) {
          if (closed || res.destroyed) return
          await delay(200)
        }
        if (!(changed || running || failed)) return next()
        res.writeHead(503, { 'Content-Type': 'application/json; charset=utf-8' })
        res.end(JSON.stringify({ detail: changed || running
          ? '新版执行器正在打包，请稍后再下载。'
          : '新版执行器打包失败，请查看本地前端服务终端中的构建错误。' }))
      })
      run()
    },
  }
}

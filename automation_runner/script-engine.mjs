import { execFileSync, spawn } from 'node:child_process'
import { mkdtemp, readFile, readdir, mkdir, unlink, lstat } from 'node:fs/promises'
import { join, isAbsolute } from 'node:path'
import { tmpdir } from 'node:os'

export function scriptProject(config) {
  if (config.script?.project === config.project && config.script?.commit) return Number(config.project)
  if (config.engine === 'midscene-desktop' && config.windowsLaunch && process.env.AUTOMATION_SCRIPT_ROOT &&
      String(config.project) === process.env.AUTOMATION_SCRIPT_PROJECT) return Number(config.project)
}

let cached
export function scriptCommit(config) {
  if (config.script) return config.script.commit
  if (!scriptProject(config)) return undefined
  if (cached?.until > Date.now()) return cached.value
  let value = ''
  try {
    value = execFileSync('git.exe', ['rev-parse', 'HEAD'], { cwd: process.env.AUTOMATION_SCRIPT_ROOT,
      encoding: 'utf8', timeout: 2500, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] }).trim()
  } catch { /* A missing checkout must not disable AI tasks. */ }
  cached = { until: Date.now() + 30000, value }
  return value
}

export function selector(script) {
  if (!/^case-[A-Za-z0-9_-]{1,120}$/.test(script.key) ||
      !/^cases\/(?:[\w-]+\/)*[\w.-]+\.ya?ml$/.test(script.file) ||
      !/^[a-f0-9]{40}$/.test(script.commit)) throw new Error('脚本标识或路径无效。')
  const id = script.key.slice(5)
  if (/^\d{5}$/.test(id) && +id >= 48973 && +id <= 49020) throw new Error('该编号由仓库映射，请使用 JOB-SWITCH 标签。')
  return id
}

export function verdict(summary, script, code) {
  const cases = summary.projects.flatMap(p => p.cases)
  const item = cases[0]
  if (cases.length !== 1 || item.name !== script.name || item.sourcePath.replaceAll('\\', '/') !== script.file)
    throw new Error('报告与指定的单条脚本不匹配，请核对标签及仓库运行条件。')
  const passed = code === 0 && summary.status === 'success' && item.status === 'success'
  const outcome = passed ? 'passed' : item.status === 'failed' ? 'failed' : 'error'
  return { outcome, actual: [script.key, script.commit.slice(0, 8), item.status, '退出码 ' + code,
    '报告 ' + summary.runId].join(' · ') }
}

export function missingReport(script, code, output) {
  const reason = /No test cases match/i.test(output) ? '未匹配到用例，请核对脚本标签、运行开关和文件筛选条件'
    : /Cannot find (module|package)|MODULE_NOT_FOUND/i.test(output) ? '脚本缺少依赖，请重新发布完整脚本包'
    : /collection error|failed to collect/i.test(output) ? '脚本收集失败，请检查用例格式和项目配置'
    : '未生成唯一有效的 summary.json，请检查脚本配置和运行开关'
  return new Error(script.key + ' · ' + reason + '（退出码 ' + code + '）。')
}

// Each completed step is atomically renamed into the per-run directory.
// Only accept evidence, never a case ID, result flag or verdict from a step.
export async function consumeSteps(dir, emit, signal, done) {
  let next = 1
  while (!signal.aborted) {
    const path = join(dir, next + '.json')
    const finished = done()
    const info = await lstat(path).catch(error => {
      if (error.code !== 'ENOENT') throw error
    })
    if (!info) {
      if (finished) return
      await new Promise(resolve => setTimeout(resolve, 100))
      continue
    }
    next++
    if (!info.isFile() || info.size > 800000) continue
    let row
    try { row = JSON.parse(await readFile(path, 'utf8')) } catch { continue }
    if (!row || typeof row.step !== 'string' || !row.step.trim() ||
        !['passed', 'failed', 'error', 'blocked'].includes(row.outcome)) continue
    const image = typeof row.jpeg === 'string' ? Buffer.from(row.jpeg, 'base64') : undefined
    const screenshot = image?.length <= 500000 && image[0] === 255 && image[1] === 216 &&
      image[2] === 255 && image.at(-2) === 255 && image.at(-1) === 217 ? image : undefined
    if (signal.aborted) return
    await emit({ step: '脚本 · ' + row.step, expected: String(row.expected ?? ''),
      actual: String(row.actual ?? ''), outcome: row.outcome, screenshot, is_result: false })
    await unlink(path).catch(() => {})
  }
}

export async function runScript(config, script, signal, emit) {
  const id = selector(script)
  const root = config.script?.root || process.env.AUTOMATION_SCRIPT_ROOT
  if (!scriptProject(config) || !isAbsolute(root) || process.platform !== 'win32')
    throw new Error('请在 Windows 节点配置项目及本地脚本目录。')
  const cwd = join(root, 'automation')
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
    /^(PATH|PATHEXT|SYSTEMROOT|COMSPEC|TEMP|TMP|USERPROFILE|LOCALAPPDATA|APPDATA|HOME|WINDIR|LASER_TRACKING_.*)$/i.test(key)))
  const git = (...args) => execFileSync('git.exe', args, { cwd: root, env, timeout: 15000, windowsHide: true,
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim()
  if (config.script ? config.script.commit !== script.commit :
      (git('rev-parse', 'HEAD') !== script.commit || git('status', '--porcelain', '--untracked-files=normal')))
    throw new Error('脚本仓库版本不符或工作区有改动，请使用干净的指定提交。')
  const dir = await mkdtemp(join(tmpdir(), 'case-script-'))
  env.LASER_TRACKING_CLIENT_EXE = config.windowsLaunch.path
  env.LASER_TRACKING_ONLY_CASE_IDS = id
  env.LASER_TRACKING_REPORT_DIR = join(dir, 'html')
  const result = join(dir, 'results')
  signal.throwIfAborted()
  let output = ''
  const steps = join(dir, 'steps')
  if (emit) {
    await mkdir(steps)
    env.LASER_TRACKING_STEP_DIR = steps
  }
  let finished = false
  const processResult = new Promise((resolve, reject) => {
    const child = spawn(config.script ? process.execPath : process.env.AUTOMATION_SCRIPT_NODE || 'node.exe',
      ['node_modules/@midscene/test/bin/midscene-test', './' + script.file, '--result-dir', result],
      { cwd, env, windowsHide: true, shell: false, stdio: ['ignore', 'pipe', 'pipe'] })
    for (const stream of [child.stdout, child.stderr]) {
      stream.setEncoding('utf8')
      stream.on('data', chunk => { output = (output + chunk).slice(-16384) })
    }
    const stop = () => {
      if (child.pid && child.exitCode === null) {
        try {
          execFileSync(join(process.env.SystemRoot, 'System32', 'taskkill.exe'),
            ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore', timeout: 8000 })
        } catch { child.kill() }
      }
    }
    signal.addEventListener('abort', stop, { once: true })
    child.once('error', reject)
    child.once('close', value => {
      signal.removeEventListener('abort', stop)
      resolve(value)
    })
  })
  const closed = processResult.finally(() => { finished = true })
  const [status, delivery] = await Promise.allSettled([closed,
    emit && consumeSteps(steps, emit, signal, () => finished)])
  signal.throwIfAborted()
  if (status.status === 'rejected') throw status.reason
  if (delivery.status === 'rejected') throw delivery.reason
  const code = status.value
  const runs = await readdir(result).catch(() => [])
  if (runs.length !== 1) throw missingReport(script, code, output)
  let summary
  try {
    summary = JSON.parse(await readFile(join(result, runs[0], 'summary.json'), 'utf8'))
  } catch (error) {
    if (error.code === 'ENOENT' || error instanceof SyntaxError) throw missingReport(script, code, output)
    throw error
  }
  return verdict(summary, script, code)
}

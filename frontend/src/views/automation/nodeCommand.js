export function buildRunnerConfig({ platformUrl, project, engine, windowsLaunch, targetName = '', readyCondition = '' }) {
  const config = { platformUrl, project, engine }
  if (engine === 'midscene-desktop') {
    if (windowsLaunch) config.windowsLaunch = windowsLaunch
    else config.targetName = targetName.trim()
    if (readyCondition.trim()) config.readyCondition = readyCondition.trim()
  }
  return config
}

function windowsRunnerSetup(localDir, node) {
  const desktop = node.platform !== 'android'
  // Only pass the EXE path as data. Do not interpolate shell syntax or launch arguments.
  const exe = encodeURIComponent(node.windows_launch?.path ?? '').replaceAll("'", '%27')
  // A path on the platform server is only useful for a local PowerShell session.
  const hint = /^[A-Za-z]:\\[^\r\n\0\u2018-\u201b]+$/.test(localDir)
    ? `'${localDir.replaceAll("'", "''")}', ` : ''
  return [
    `  $dirs = @(${hint}$PWD.Path, (Join-Path $PWD 'automation_runner'), (Join-Path $HOME 'automation_runner'))`,
    '  if ($env:AUTOMATION_RUNNER_DIR) { $dirs = @($env:AUTOMATION_RUNNER_DIR) }',
    '  $runnerDir = $dirs | Where-Object {',
    "    (Test-Path -LiteralPath (Join-Path $_ 'run.mjs') -PathType Leaf) -and",
    "    (Test-Path -LiteralPath (Join-Path $_ 'package.json') -PathType Leaf)",
    '  } | Select-Object -First 1',
    "  if (!$runnerDir) { Write-Warning '未找到执行器，请进入 automation_runner 目录或设置 AUTOMATION_RUNNER_DIR 后重试。'; return }",
    "  if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Write-Warning '请先安装 Node.js 22.12 或更高版本及 npm。'; return }",
    `  if (!(Test-Path -LiteralPath (Join-Path $runnerDir 'node_modules\\@midscene\\${desktop ? 'computer' : 'android'}\\package.json'))) { Write-Warning "请先在 $runnerDir 中运行 npm ci 安装依赖。"; return }`,
    ...(desktop ? [
      "  $configFile = Join-Path $runnerDir 'automation-node.json'",
      '  if (!(Test-Path -LiteralPath $configFile -PathType Leaf)) { Write-Warning "缺少 $configFile 。请到「自动执行 → 新建任务」下载执行器配置，放入上述目录。"; return }',
      '  try { $config = Get-Content -Raw -Encoding UTF8 -LiteralPath $configFile -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop }',
      '  catch { Write-Warning "无法读取 $configFile ，请重新下载执行器配置。"; return }',
      "  if ($config.engine -ne 'midscene-desktop' -or !$config.windowsLaunch.path) { Write-Warning '该配置不包含 Windows 软件启动路径，请选择当前节点重新下载。'; return }",
      ...(Number.isSafeInteger(node.windows_project) ? [
        `  if ($config.project -ne ${node.windows_project}) { Write-Warning "项目不匹配。节点项目 ID 为 ${node.windows_project}，本地为 $($config.project)。请重新下载并替换 $configFile"; return }`,
      ] : []),
      ...(exe ? [
        `  $expectedExe = [Uri]::UnescapeDataString('${exe}')`,
        '  if ($config.windowsLaunch.path -cne $expectedExe) {',
        '    Write-Warning "启动路径不一致。节点路径为 $expectedExe，本地路径为 $($config.windowsLaunch.path)。请重新下载并替换 $configFile"',
        '    return',
        '  }',
      ] : []),
      '  if (!(Test-Path -LiteralPath $config.windowsLaunch.path -PathType Leaf)) { Write-Warning "未找到启动程序 $($config.windowsLaunch.path)，请核对执行节点的启动路径。"; return }',
    ] : []),
    '  Write-Host "执行器目录  $runnerDir"',
  ]
}

// Check local files before exchanging the single-use ticket for a session.
export function nodeCommand(node, ticket, origin, shell, runnerDir = '') {
  if (!/^join_[A-Za-z0-9_-]{43}$/.test(ticket)) throw new Error('接入码格式错误')
  const base = new URL(origin).origin
  if (!/^https?:\/\//.test(base) || base.includes("'")) throw new Error('平台地址无效')
  const connect = `${base}/api/automation/worker/connect/`
  const heartbeat = `${base}/api/automation/heartbeat/`
  const android = node.platform === 'android'
  const localDir = ['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname) ? runnerDir : ''
  const failure = '无法接入节点，请检查平台地址并重新复制启动命令。'
  if (shell === 'bash') {
    return [
      '(',
      ...(android ? [
        '  if [[ -n "$AUTOMATION_RUNNER_DIR" ]]; then cd -- "$AUTOMATION_RUNNER_DIR" || exit 1',
        '  elif [[ ! -f run.mjs && -f automation_runner/run.mjs ]]; then cd automation_runner || exit 1',
        '  elif [[ ! -f run.mjs && -f "$HOME/automation_runner/run.mjs" ]]; then cd "$HOME/automation_runner" || exit 1; fi',
        "  [[ -f run.mjs && -f package.json ]] || { echo '请进入 automation_runner 目录或设置 AUTOMATION_RUNNER_DIR 后重试。' >&2; exit 1; }",
        "  [[ -f node_modules/@midscene/android/package.json ]] || { echo '请在 automation_runner 目录运行 npm ci 安装依赖。' >&2; exit 1; }",
      ] : []),
      `  node_key=$(curl -fsS --max-time 10 -H @- -d '{}' '${connect}' <<< 'Authorization: Bearer ${ticket}')`,
      `  [[ "$node_key" =~ ^exec_[a-zA-Z0-9_-]{43}$ ]] || { printf '%s\\n' '${failure}' >&2; exit 1; }`,
      ...(android ? [
        `  export AUTOMATION_PLATFORM_URL='${base}'`,
        '  export AUTOMATION_NODE_TOKEN="$node_key"',
        '  npm run android',
      ] : [
        '  while true; do',
        `    if curl -fsS --max-time 10 -H @- -H 'Content-Type: application/json' -d '{}' '${heartbeat}' >/dev/null <<< "Authorization: Bearer $node_key"; then`,
        "      printf '%s\\n' '心跳已发送'",
        '    else',
        "      printf '%s\\n' '心跳发送失败，30 秒后重试。' >&2",
        '    fi',
        '    sleep 30',
        '  done',
      ]),
      ')',
    ].join('\n')
  }

  return [
    '& {',
    ...(android || node.windows_launch ? windowsRunnerSetup(localDir, node) : []),
    '  try {',
    `    $nodeKey = Invoke-RestMethod -Uri '${connect}' -Method Post -Headers @{ Authorization = 'Bearer ${ticket}' } -TimeoutSec 10 -MaximumRedirection 0 -ErrorAction Stop`,
    "    if ($nodeKey -cnotmatch '^exec_[a-zA-Z0-9_-]{43}$') { throw 'Invalid response' }",
    `  } catch { Write-Warning '${failure}'; return }`,
    ...(android || node.windows_launch ? [
      '  $previousToken = $env:AUTOMATION_NODE_TOKEN',
      '  $previousUrl = $env:AUTOMATION_PLATFORM_URL',
      '  try {',
      `    $env:AUTOMATION_PLATFORM_URL = '${base}'`,
      '    $env:AUTOMATION_NODE_TOKEN = $nodeKey',
      android ? '    npm.cmd --prefix "$runnerDir" run android' : '    npm.cmd --prefix "$runnerDir" start -- ./automation-node.json',
      '  } finally {',
      '    $env:AUTOMATION_NODE_TOKEN = $previousToken',
      '    $env:AUTOMATION_PLATFORM_URL = $previousUrl',
      '  }',
    ] : [
      '  $headers = @{ Authorization = "Bearer $nodeKey" }',
      '  while ($true) {',
      '    try {',
      `      Invoke-RestMethod -Uri '${heartbeat}' -Method Post -Headers $headers -ContentType 'application/json' -Body '{}' -TimeoutSec 10 -MaximumRedirection 0 -ErrorAction Stop | Out-Null`,
      "      Write-Host '心跳已发送'",
      '    } catch {',
      "      Write-Warning '心跳发送失败，30 秒后重试。'",
      '    }',
      '    Start-Sleep -Seconds 30',
      '  }',
    ]),
    '}',
  ].join('\n')
}

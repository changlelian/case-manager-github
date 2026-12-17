export const isHeartbeatCommand = node => node.platform !== 'android' && !node.windows_launch

export function nodeVersion(node) {
  // Older runners omitted the final .0 in their heartbeat.
  const match = /^automation-runner\/(\d+\.\d+)(\.\d+)?(?:\/[^/]+)?$/.exec(node.agent_version)
  if (match) return `v${match[1]}${match[2] || '.0'}`
  if (node.agent_version) return '未识别'
  if (isHeartbeatCommand(node) && node.last_seen_at) return '仅心跳'
  return '未上报'
}

export function runnerDownloadLabel(host, version) {
  const name = host === 'linux' ? 'Linux' : 'Windows'
  return version ? `下载 ${name} v${version}` : `下载 ${name} 版`
}

export function commandOptions(node) {
  const windows = { host: 'Windows', shell: 'powershell', terminal: 'PowerShell' }
  const linux = { host: 'Linux', shell: 'bash', terminal: 'Bash' }
  if (node.platform === 'android') return [windows, linux]
  return [node.platform === 'linux' ? linux : windows]
}

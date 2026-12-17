// Hand the stream to the browser download manager. Keep both the login token and
// the one-time download code out of URLs, browser history and access logs.
export function startRunnerDownload(id, host, code, onError) {
  if (!code || typeof code !== 'string') throw new Error('invalid download response')
  const target = 'node-runner-download'
  let frame = document.getElementById(target)
  if (!frame) {
    frame = document.createElement('iframe')
    frame.hidden = true
    frame.name = frame.id = target
    document.body.append(frame)
  }
  frame.onload = () => {
    // Successful attachments are never rendered inside this frame.
    try {
      if (frame.contentWindow.location.href === 'about:blank') return
    } catch { /* An error page may refuse framing. */ }
    onError('执行器下载请求未成功，请刷新页面后重新下载。')
  }
  const form = document.createElement('form')
  form.hidden = true
  form.method = 'post'
  form.action = '/api/automation/execution-nodes/' + encodeURIComponent(id) + '/download/'
  form.target = target
  for (const [name, value] of Object.entries({ host, download_code: code })) {
    const field = document.createElement('input')
    field.type = 'hidden'
    field.name = name
    field.value = value
    form.append(field)
  }
  document.body.append(form)
  try { form.submit() } finally { form.remove() }
}

export function runnerDownloadError(error) {
  const { data, status } = error.response || {}
  const detail = data?.detail || (Array.isArray(data) && data[0])
  if (typeof detail === 'string' && detail) return detail
  if (status === 404) return '当前平台没有执行器下载接口，或该节点已移除。请刷新并检查部署版本。'
  if (status) return '无法准备执行器下载，平台返回 HTTP ' + status + '。'
  if (error.code === 'ECONNABORTED') return '平台响应超时，请检查网络后重新下载。'
  return '未能启动下载，请检查平台连接和浏览器下载设置。'
}

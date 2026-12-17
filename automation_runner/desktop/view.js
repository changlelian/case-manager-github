const el = id => document.getElementById(id)
const labels = { connecting: '正在连接', working: '执行中', online: '节点在线', error: '连接异常', stopped: '已停止' }
for (const id of ['stop', 'restart', 'quit', 'install', 'license']) el(id).onclick = () => window.runner.send(id)
el('login').onchange = event => window.runner.send('login', event.target.checked)
window.runner.subscribe(data => {
  for (const field of ['name', 'message', 'platform', 'origin', 'target']) {
    if (data[field]) el(field).textContent = data[field]
  }
  el('version').textContent = 'v' + data.version
  el('log').textContent = data.log.join('\n')
  el('auto').hidden = data.auto == null
  el('login').checked = Boolean(data.auto)
  el('status').className = data.state
  el('status').textContent = labels[data.state]
  el('setup').hidden = !data.needsAdb
  el('devices').hidden = !data.devices?.length
  el('devices').replaceChildren(...(data.devices || []).map(d => {
    const button = document.createElement('button')
    button.textContent = d.label + ' · ' + d.serial
    button.onclick = () => window.runner.send('pair', d.serial)
    return button
  }))
  el('stop').hidden = data.state === 'stopped'
  el('restart').textContent = data.state === 'stopped' ? '启动执行器' : '重新连接'
  el('restart').disabled = el('stop').disabled = ['working', 'connecting'].includes(data.state)
})

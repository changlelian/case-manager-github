const { contextBridge, ipcRenderer } = require('electron')
contextBridge.exposeInMainWorld('runner', {
  subscribe: callback => ipcRenderer.on('status', (_, data) => callback(data)),
  send: (action, value) => ipcRenderer.send('action', action, value),
})

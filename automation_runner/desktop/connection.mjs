import { open, mkdir, readFile, writeFile, rename } from 'node:fs/promises'
import { join } from 'node:path'
import { createHash } from 'node:crypto'

const hash = value => createHash('sha256').update(value).digest('hex')

export async function readEnrollment(path) {
  const file = await open(path, 'r')
  try {
    const { size } = await file.stat()
    const end = Buffer.alloc(12)
    await file.read(end, 0, 12, size - 12)
    const bytes = end.readUInt32LE(0)
    if (end.toString('ascii', 4) !== 'CMNODE01' || bytes > 4096 || size < 12 + bytes) {
      throw new Error('缺少接入信息，请从平台下载专属执行器。')
    }
    const json = Buffer.alloc(bytes)
    await file.read(json, 0, bytes, size - bytes - 12)
    const data = JSON.parse(json.toString())
    const origin = new URL(data.origin)
    if (origin.origin !== data.origin || !['https:', 'http:'].includes(origin.protocol) ||
        !Number.isSafeInteger(data.id) || !/^init_[\w-]{43}$/.test(data.ticket) ||
        !['android', 'windows', 'linux'].includes(data.platform)) throw new Error('节点信息无效，请重新下载。')
    return data
  } finally { await file.close() }
}

export function sessionStore(root, info, vault) {
  // A fresh download can re-enroll after an administrator revokes an old installation.
  const key = hash(JSON.stringify([info.origin, info.id, info.ticket]))
  const file = join(root, key + '.session')
  return {
    async load() {
      let buf
      try { buf = await readFile(file) } catch (e) {
        if (e.code === 'ENOENT') return null
        throw e
      }
      if (buf[0] === 1) {
        if (!vault) throw new Error('请解锁系统密钥环并使用原桌面账号运行。')
        return vault.decryptString(buf.subarray(1))
      }
      return buf.subarray(1).toString()
    },
    async save(token) {
      await mkdir(root, { recursive: true, mode: 0o700 })
      const value = vault ? vault.encryptString(token) : Buffer.from(token)
      await writeFile(file + '.tmp', Buffer.concat([Buffer.from([vault ? 1 : 0]), value]), { mode: 0o600 })
      await rename(file + '.tmp', file)
    },
  }
}

export async function bind(info, store, redeem) {
  const saved = await store.load()
  const token = saved ?? await redeem(info.ticket)
  if (!/^desk_[\w-]{43}$/.test(token)) throw new Error('接入信息无效，请确认平台已更新。')
  if (!saved) await store.save(token)
  return token
}

export async function platformRequest(origin, token, endpoint, body, send = fetch) {
  const response = await send(new URL('/api/automation/worker/' + endpoint, origin), {
    method: body === undefined ? 'GET' : 'POST', redirect: 'error',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(15000), body: JSON.stringify(body),
  }).catch(error => {
    throw new Error('连接不到平台，请检查当前网络与平台地址。', { cause: error.cause ?? error })
  })
  if (!response.ok) {
    const message = [401, 403].includes(response.status) ? '接入已过期或已撤销。请检查节点是否启用并重新下载。'
      : response.status === 409 ? '设备已绑定或节点已变化，请核对节点的设备序列号。'
      : '平台请求失败（HTTP ' + response.status + '）'
    throw Object.assign(new Error(message), { status: response.status })
  }
  return endpoint === 'connect/' ? response.text() : response.json()
}

export function validateNode(info, node) {
  if (node.id !== info.id || node.platform !== info.platform) throw new Error('节点已更换，请重新下载。')
  if (node.platform === 'windows') {
    const launch = node.windows_launch
    if (!launch || hash(JSON.stringify([launch.path, ...launch.arguments])) !== info.targetHash) {
      throw new Error('被测程序路径或启动参数已变更。请核对后重新下载执行器。')
    }
  }
}

export function detectDevices(output) {
  return output.split(/\r?\n/).flatMap(line => {
    const match = /^([a-zA-Z0-9][\w.:-]*)\s+(device|offline|unauthorized)\b/.exec(line)
    if (!match) return []
    const model = /\bmodel:(\S+)/.exec(line)?.[1]
    return [{ serial: match[1], state: match[2], label: model?.replaceAll('_', ' ') || match[1] }]
  })
}

export function chooseDevice(devices, serial) {
  const allowed = devices.filter(d => d.state === 'device')
  if (!serial && allowed.length > 1) throw Object.assign(new Error('检测到多台设备，请选择要绑定的设备。'), { devices: allowed })
  const target = serial ? devices.find(d => d.serial === serial) : allowed[0] ?? devices[0]
  if (!target) throw new Error(serial ? '未找到指定设备 ' + serial + '，请核对序列号和 USB 连接。' : '请连接手机并开启 USB 调试，或启动模拟器。')
  if (target.state === 'unauthorized') throw new Error('请解锁手机，允许此电脑进行 USB 调试授权。')
  if (target.state !== 'device') throw new Error('Android 设备离线，请检查 USB 数据线和调试状态。')
  return target.serial
}

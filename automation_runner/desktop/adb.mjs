import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { createHash } from 'node:crypto'
import { createWriteStream } from 'node:fs'
import { access, mkdir, rename, rm, mkdtemp } from 'node:fs/promises'
import { join, delimiter } from 'node:path'
import { pipeline } from 'node:stream/promises'
import yauzl from 'yauzl'
import { detectDevices } from './connection.mjs'

const execute = promisify(execFile)
const win = process.platform === 'win32'
const binary = win ? 'adb.exe' : 'adb'
const release = '37.0.3'
const checksum = win ? '89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d'
  : '214548146cadb2ca3508143d8a1d4be4c59de5bb837253e3ede89ed74cf450d1'

export async function unpackTools(bytes, dir, expected = checksum) {
  if (createHash('sha256').update(bytes).digest('hex') !== expected) throw new Error('Android 工具包校验失败。')
  const zip = await promisify(yauzl.fromBuffer)(bytes, { lazyEntries: true })
  try {
    await new Promise((resolve, reject) => {
      zip.on('error', reject).once('end', resolve)
      zip.on('entry', async entry => {
        try {
          const name = entry.fileName.split('/')[1]
          if (['adb', 'adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'NOTICE.txt', 'source.properties'].includes(name)
              && entry.fileName === 'platform-tools/' + name) {
            const src = await promisify(zip.openReadStream.bind(zip))(entry)
            await pipeline(src, createWriteStream(join(dir, name), { mode: 0o700, flags: 'wx' }))
          }
          zip.readEntry()
        } catch (error) { reject(error) }
      })
      zip.readEntry()
    })
  } finally { zip.close() }
  await access(join(dir, binary))
}

async function install(root, dest) {
  const url = 'https://dl.google.com/android/repository/platform-tools_r' + release + (win ? '-win.zip' : '-linux.zip')
  const response = await fetch(url, { signal: AbortSignal.timeout(90000) })
  if (!response.ok) throw new Error('Android 工具下载失败，请检查网络。')
  await mkdir(root, { recursive: true })
  const temp = await mkdtemp(join(root, 'adb-'))
  try {
    await unpackTools(Buffer.from(await response.arrayBuffer()), temp)
    await rename(temp, dest)
  } finally { await rm(temp, { recursive: true, force: true }) }
}

export async function prepareAdb(root, allowInstall) {
  const dest = join(root, 'platform-tools-' + release)
  const paths = [dest]
  for (const sdk of [process.env.ANDROID_HOME, process.env.ANDROID_SDK_ROOT,
    win && process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, 'Android', 'Sdk')]) {
    if (sdk) paths.push(join(sdk, 'platform-tools'))
  }
  const options = { windowsHide: true, timeout: 10000 }
  let found = false
  for (const dir of [...paths, null]) {
    try {
      await execute(dir ? join(dir, binary) : binary, ['version'], options)
      if (dir) process.env.PATH = dir + delimiter + process.env.PATH
      found = true
      break
    } catch { /* try another SDK location */ }
  }
  if (!found) {
    if (!allowInstall) throw Object.assign(new Error('缺少 ADB，安装 Android 平台工具后即可检测设备。'), { needsAdb: true })
    try {
      await install(root, dest)
      process.env.PATH = dest + delimiter + process.env.PATH
    } catch (error) {
      throw Object.assign(new Error('无法安装 Android 工具，请检查网络或使用已安装的 SDK。' + error.message), { needsAdb: true })
    }
  }
  return detectDevices((await execute('adb', ['devices', '-l'], options)).stdout)
}

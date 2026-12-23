import { createHash, verify } from 'node:crypto'
import { createWriteStream } from 'node:fs'
import { access, mkdir, mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { pipeline } from 'node:stream/promises'
import { promisify } from 'node:util'
import yauzl from 'yauzl'

async function unpack(file, folder) {
  const zip = await promisify(yauzl.open)(file, { lazyEntries: true })
  let total = 0
  try {
    await new Promise((resolve, reject) => {
      zip.once('error', reject).once('end', resolve)
      zip.on('entry', async entry => {
        try {
          const parts = entry.fileName.split('/')
          total += entry.uncompressedSize
          if (parts[0] !== 'automation' || parts.some(p => !p || /[\\:\x00]|[. ]$/.test(p)) ||
              total > 1024 ** 3 || (entry.externalFileAttributes >>> 16 & 0xf000) === 0xa000)
            throw new Error('脚本包包含无效文件')
          await mkdir(join(folder, ...parts.slice(0, -1)), { recursive: true })
          const stream = await promisify(zip.openReadStream.bind(zip))(entry)
          await pipeline(stream, createWriteStream(join(folder, ...parts), { flags: 'wx' }))
          zip.readEntry()
        } catch (e) { reject(e) }
      })
      zip.readEntry()
    })
  } finally { zip.close() }
}

export async function syncScripts({ info, token, root }, node, report, send = fetch) {
  const pkg = node.script
  if (!pkg) return null
  if (pkg.error) throw new Error(pkg.error)
  const { commit, sha256, size, signature } = pkg
  if (!info.scriptKey) throw new Error('请在平台发布脚本包后重新下载节点执行器')
  if (!/^[a-f0-9]{40}$/.test(commit) || !/^[a-f0-9]{64}$/.test(sha256) ||
      !Number.isSafeInteger(size) || size <= 0 || size > 512 * 1024 ** 2 ||
      !verify(null, Buffer.from([node.project, commit, size, sha256].join(':')),
        { key: Buffer.from(info.scriptKey, 'base64'), format: 'der', type: 'spki' }, Buffer.from(signature, 'base64')))
    throw new Error('脚本包签名不匹配，请核对发布平台并重新下载执行器')
  const group = createHash('sha256').update(info.origin + '/' + info.id).digest('hex').slice(0, 16)
  const dir = join(root, 'scripts', group)
  const dest = join(dir, sha256.slice(0, 20))
  const cli = 'automation/node_modules/@midscene/test/bin/midscene-test'
  const result = { root: dest, commit, project: node.project }
  if (await readFile(join(dest, '.ready'), 'utf8').catch(() => '') === sha256) {
    await access(join(dest, cli))
    return result
  }
  report({ message: '正在同步脚本及依赖 · ' + commit.slice(0, 8) })
  await mkdir(dir, { recursive: true })
  const temp = await mkdtemp(join(dir, 'stage-'))
  try {
    const url = new URL('/api/automation/worker/desktop/scripts/' + commit + '/', info.origin)
    const response = await send(url, { redirect: 'error', headers: { Authorization: 'Bearer ' + token },
      signal: AbortSignal.timeout(180000) })
    if (!response.ok) throw new Error('脚本包下载失败 HTTP ' + response.status)
    const file = join(temp, 'download.zip')
    const hash = createHash('sha256')
    let count = 0
    await pipeline(response.body, async function* (stream) {
      for await (const chunk of stream) {
        count += chunk.length
        if (count > size) throw new Error('脚本包大小超出预期')
        hash.update(chunk)
        yield chunk
      }
    }, createWriteStream(file, { flags: 'wx' }))
    if (count !== size || hash.digest('hex') !== sha256) throw new Error('脚本包完整性校验失败')
    await unpack(file, temp)
    await access(join(temp, cli))
    await access(join(temp, 'automation/midscene.config.ts'))
    await rm(file)
    await writeFile(join(temp, '.ready'), sha256, { flag: 'wx' })
    await rename(temp, dest)
    report({ message: '脚本已同步 · ' + commit.slice(0, 8) })
    return result
  } finally { await rm(temp, { recursive: true, force: true }) }
}

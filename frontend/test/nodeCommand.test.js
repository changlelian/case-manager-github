import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { promisify } from 'node:util'
import { buildRunnerConfig, nodeCommand } from '../src/views/automation/nodeCommand.js'

test('downloaded runner settings keep the project and app without pinning a case version', () => {
  const base = { platformUrl: 'http://localhost:5173', project: 47 }
  const desktop = { ...base, engine: 'midscene-desktop', readyCondition: '页面已就绪' }
  const windowsLaunch = { path: 'D:\\Demo.exe', arguments: [] }
  const obsolete = { version: 85, softwareVersion: 'v1' }
  assert.deepEqual(buildRunnerConfig({ ...desktop, windowsLaunch, ...obsolete }), { ...desktop, windowsLaunch })
  assert.deepEqual(buildRunnerConfig({ ...desktop, targetName: ' Demo ' }), { ...desktop, targetName: 'Demo' })
  assert.deepEqual(buildRunnerConfig({ ...base, ...obsolete, engine: 'simulator' }), { ...base, engine: 'simulator' })
})

const ticket = 'join_' + 'v'.repeat(43)
const origin = 'https://qa.example.org:8080'

for (const [platform, shell, launch, expected] of [
  ['windows', 'powershell', true, 'npm.cmd --prefix "$runnerDir" start -- ./automation-node.json'],
  ['windows', 'powershell', false, '/automation/heartbeat/'],
  ['android', 'powershell', false, 'npm.cmd --prefix "$runnerDir" run android'],
  ['android', 'bash', false, 'npm run android'],
  ['linux', 'bash', false, '/automation/heartbeat/'],
]) {
  test(`${platform} ${shell} ${expected} uses one ticket without prompting${launch ? ' for desktop' : ''}`, () => {
    const node = { platform, windows_launch: launch, credential: 'secret-do-not-embed' }
    const command = nodeCommand(node, ticket, origin, shell)
    assert.ok(command.includes(`${origin}/api/automation/worker/connect/`))
    assert.equal(command.split(ticket).length, 2)
    assert.ok(command.includes(expected))
    assert.doesNotMatch(command, /Read-Host|read -|secret-do-not-embed|输入节点凭证/)
    if (platform === 'android' || launch) {
      assert.match(command, /AUTOMATION_NODE_TOKEN/)
      for (const check of ['run.mjs', 'package.json', 'node_modules', 'AUTOMATION_RUNNER_DIR']) {
        assert.ok(command.includes(check) && command.indexOf(check) < command.indexOf(ticket))
      }
    } else {
      assert.doesNotMatch(command, /run\.mjs|node_modules/)
    }
  })
}

test('refuses malformed tickets instead of pasting them into a shell', () => {
  assert.throws(() => nodeCommand({ platform: 'windows' }, ticket + "'", origin, 'powershell'))
})

test('only local commands include the quoted checkout path', () => {
  const path = "D:\\项目 1\\QA's\\automation_runner"
  const node = { platform: 'windows', windows_launch: true }
  const command = nodeCommand(node, ticket, 'http://localhost:5173', 'powershell', path)
  assert.ok(command.includes("'D:\\项目 1\\QA''s\\automation_runner'"))
  assert.ok(command.indexOf('automation-node.json') < command.indexOf(ticket))
  assert.ok(!nodeCommand(node, ticket, origin, 'powershell', path).includes('项目 1'))
})

test('PowerShell from System32 checks for the config before redeeming a ticket, then runs npm in the runner directory',
  { skip: process.platform !== 'win32' }, async t => {
    const root = resolve(tmpdir())
    const runner = await mkdtemp(join(root, 'qa-runner 测试 '))
    t.after(async () => {
      assert.equal(dirname(runner), root)
      assert.ok(basename(runner).startsWith('qa-runner 测试 '))
      await rm(runner, { recursive: true, force: true })
    })
    const session = 'exec_' + 'x'.repeat(43)
    let requests = 0
    const server = createServer((req, res) => {
      requests++
      if (req.url !== '/api/automation/worker/connect/' || req.headers.authorization !== `Bearer ${ticket}`) {
        return res.writeHead(401).end()
      }
      res.writeHead(200, { 'Content-Type': 'text/plain' }).end(session)
    })
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    t.after(() => server.close())
    const url = `http://127.0.0.1:${server.address().port}`
    const exe = join(runner, "Client's [测试] $app.exe")
    const command = nodeCommand({
      platform: 'windows', windows_project: 47, windows_launch: { path: exe },
    }, ticket, url, 'powershell', runner)
    const dependency = join(runner, 'node_modules', '@midscene', 'computer')
    await mkdir(dependency, { recursive: true })
    await writeFile(join(dependency, 'package.json'), '{}')
    await writeFile(join(runner, 'package.json'), JSON.stringify({ scripts: { start: 'node run.mjs' } }))
    await writeFile(join(runner, 'run.mjs'), `
      import { readFileSync } from 'node:fs'
      const config = JSON.parse(readFileSync(process.argv[2], 'utf8'))
      if (config.platformUrl === process.env.AUTOMATION_PLATFORM_URL &&
          process.env.AUTOMATION_NODE_TOKEN === '${session}') console.log('RUNNER_STARTED')
    `)
    const run = () => promisify(execFile)('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
      cwd: join(process.env.SystemRoot, 'System32'), windowsHide: true, timeout: 20000,
      env: { ...process.env, AUTOMATION_RUNNER_DIR: '' },
    })
    assert.match((await run()).stdout, /automation-node\.json/)
    assert.equal(requests, 0)
    const writeConfig = (project, path) => writeFile(join(runner, 'automation-node.json'), JSON.stringify({
      platformUrl: url, engine: 'midscene-desktop', project, windowsLaunch: { path },
    }))
    await writeConfig(42, exe)
    assert.match((await run()).stdout, /47.*42/)
    await writeConfig(47, 'D:\\OldClient.exe')
    assert.match((await run()).stdout, /OldClient\.exe/)
    await writeConfig(47, exe)
    assert.match((await run()).stdout, /Client's/)
    assert.equal(requests, 0)
    await writeFile(exe, '')
    assert.match((await run()).stdout, /RUNNER_STARTED/)
    assert.equal(requests, 1)
  })

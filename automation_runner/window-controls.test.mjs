import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { setTimeout as sleep } from 'node:timers/promises'
import { WindowDevice } from './window-device.mjs'
import { caption, replayControl, learnControl } from './control-locator.mjs'
import { readButtonStates } from './button-state.mjs'
import { verifyEvidence } from './assertions.mjs'

// Opt-in desktop smoke test. A private, nearly transparent WinForms fixture
// receives the actual window-local messages. No installed client is touched.
test('Win32 UIA reads, clicks, waits for an edit, replaces and verifies text in a private window', {
  skip: process.platform !== 'win32' || process.env.RUN_UIA_SMOKE !== '1', timeout: 30000,
}, async () => {
  const targetName = 'UIA-test-' + randomUUID()
  const script = `
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition @'
public class Fixture : System.Windows.Forms.Form {
  protected override bool ShowWithoutActivation { get { return true; } }
  protected override System.Windows.Forms.CreateParams CreateParams {
    get { var p = base.CreateParams; p.ExStyle |= 0x80; return p; }
  }
}
'@
    $f = [Fixture]::new()
    $f.Text = $env:UIA_FIXTURE_TITLE
    $f.Opacity = 0.01
    # WinForms suppresses Click when another window covers the button on
    # MouseUp. Keep only this opt-in fixture unobscured and non-activating.
    $f.TopMost = $true
    $b = [Windows.Forms.Button]::new()
    $b.Name = 'open'
    $b.Text = $b.AccessibleName = '新增工件库'
    $b.SetBounds(10, 10, 140, 40)
    $t = [Windows.Forms.TextBox]::new()
    $t.Name = 'name'
    $t.AccessibleName = '工件库名称'
    $t.Text = 'before'
    $t.SetBounds(10, 70, 140, 35)
    $t.Visible = $false
    $confirm = [Windows.Forms.Button]::new()
    $confirm.Text = $confirm.AccessibleName = '确定'
    $confirm.SetBounds(160, 10, 100, 40)
    $confirm.Enabled = $false
    $f.Controls.Add($confirm)
    $b.Add_Click({ $t.Visible = !$t.Visible; $confirm.Enabled = $t.Visible })
    $f.Controls.Add($b)
    $f.Controls.Add($t)
    $combo = [Windows.Forms.ComboBox]::new()
    $combo.DropDownStyle = [Windows.Forms.ComboBoxStyle]::DropDownList
    $combo.SetBounds(10, 120, 140, 30)
    $null = $combo.Items.Add('A')
    $combo.SelectedIndex = 0
    $f.Controls.Add($combo)
    $f.Add_Shown({ [Console]::WriteLine('ready') })
    [Windows.Forms.Application]::Run($f)
  `
  const child = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-EncodedCommand',
    Buffer.from(script, 'utf16le').toString('base64')], {
    windowsHide: true, env: { ...process.env, UIA_FIXTURE_TITLE: targetName },
  })
  const device = new WindowDevice({ targetName })
  const signal = AbortSignal.timeout(20000)
  // PostMessage queues the click. Read until WinForms has handled it instead
  // of racing the fixture's message loop on a busy test host.
  const waitForEdit = async visible => {
    const deadline = performance.now() + 2000
    do {
      const rows = await device.controls(signal)
      if (rows.some(r => caption(r) === '新增工件库') &&
          rows.some(r => caption(r) === '工件库名称') === visible) return rows
      await sleep(20, undefined, { signal })
    } while (performance.now() < deadline)
    assert.fail('Expected edit visibility: ' + visible)
  }
  try {
    await once(child.stdout, 'data', { signal })
    const before = await device.controls(signal)
    const target = before.find(r => caption(r) === '新增工件库')
    assert.ok(target, JSON.stringify(before))
    assert.equal((await device.controls(signal, { evidence: true })).length, 0)
    const checkButton = async expected => {
      const image = await device.evidence()
      const buttons = await readButtonStates(device, expected, signal)
      const result = await verifyEvidence({ createInsight: assert.fail }, expected, [{ number: 1, image, buttons }], signal)
      assert.ok(result.passed, result.actual)
    }
    await checkButton('“确定”禁用')
    assert.equal(target.expanded, null)
    assert.equal(before.find(r => r.role === 'ComboBox')?.expanded, false, JSON.stringify(before))
    const fresh = await device.controls(signal)
    assert.equal(await device.activateControl(target, { kind: 'tap' }, signal), false)
    const open = fresh.find(r => caption(r) === '新增工件库')
    assert.equal(await device.activateControl(open, { kind: 'tap' }, signal), true)
    const after = await waitForEdit(true)
    await checkButton('“确定”可用')
    const edit = after.find(r => caption(r) === '工件库名称')
    assert.ok(edit, JSON.stringify(after))
    const action = { kind: 'tap', name: '新增工件库' }
    const locator = learnControl(action, { before, target, after })
    assert.ok(locator?.state?.label)
    const current = await device.controls(signal)
    assert.equal(await device.activateControl(current.find(r => caption(r) === '新增工件库'), action, signal), true)
    await waitForEdit(false)
    assert.equal(await replayControl(action, locator, device, signal), true)
    const input = { kind: 'input', name: '工件库名称', value: '示例123' }
    assert.equal(await replayControl(input, { control: locator.state }, device, signal), true)
    await assert.rejects(device.pointer('tap', { x: 10, y: 10 }), /截图/)
  } finally {
    await device.destroy()
    child.kill()
  }
})

import { isIPv4 } from 'node:net'
import { effectFor, permitted } from './step-guard.mjs'
import { skillConnection } from './skill-connection.mjs'

// Permissions come from the frozen task, never from a prompt or the active screen.
// Midscene decides how to reach a goal. This boundary only admits device actions.
export function nativeActions(item, readPeers, env) {
  const { document, android } = item.native
  const config = item.policy.preparation
  const sensor = config?.sensor
  let sensorIndex = -1, visual
  if (sensor) {
    const grants = item.skills.filter(s => s.kind === 'overview').map(s => s.rules)
      .filter(r => r?.prepare_sensor || r?.reuse_sensor_ip)
    const bySkill = sensor.mode === 'skill'
    const before = document.lifecycle.beforeEach
    sensorIndex = before.findIndex((s, i) => s.node === 'aiAct' &&
      (!sensor.ip || s.input.prompt.includes(sensor.ip)) &&
      before[i + 1]?.node === 'aiAssert' && before[i + 1].input.prompt === sensor.condition)
    const approved = grants.length && grants.every(r => (r.prepare_sensor === true) === bySkill &&
      (r.reuse_sensor_ip || '') === (sensor.ip || ''))
    const supported = bySkill ? env?.device : !sensor.mode && sensor.ip && readPeers
    if (android || !approved || !supported || sensorIndex < 0 || (sensor.ip && !isIPv4(sensor.ip))) {
      throw new Error('传感器准备缺少匹配的 Windows 目标、应用概览授权或前置断言。')
    }
    if (bySkill) visual = skillConnection(env, sensor)
  }
  let count = 0, selected = false, connected = false

  async function checkPeer(signal, after) {
    const peers = await readPeers(signal)
    signal.throwIfAborted()
    if (after ? peers.length !== 1 || peers[0] !== sensor.ip : peers.length !== 0) {
      throw new Error(after ? '未能核实客户端已连接指定传感器 ' + sensor.ip + '，未进入正式步骤。'
        : '客户端已有传感器连接，禁止重复连接或切换目标。')
    }
  }

  return {
    async before(step, type, args = {}) {
      const { signal, node, input, action, effects, preIndex } = step
      signal.throwIfAborted()
      const target = args.locate?.description || args.locate?.prompt || ''
      const effect = effectFor(type, target, args)
      if (node === 'aiAssert' || node === 'aiWaitFor') throw new Error('等待和断言仅允许读取界面。')
      if (preIndex == null) {
        if (node === 'aiInput' && (type !== 'Input' || args.value !== input.value) ||
            node === 'aiTap' && type !== 'Tap' ||
            node === 'aiKeyboardPress' && (type !== 'KeyboardPress' || args.keyName !== input.keyName)) {
          throw new Error('动作与 YAML 节点不一致。')
        }
        if (effect && (effects.has(effect[0]) || !permitted(action, effect, type))) {
          throw new Error('已阻止未授权或重复的' + effect[0] + '操作。')
        }
        if (effect) effects.add(effect[0])
        return
      }

      if (node !== 'aiAct' || !config || ++count > config.max_actions) throw new Error('前置准备未获授权或超过操作次数。')
      if (!['Tap', 'Scroll', 'Swipe', 'Hover'].includes(type) || effect ||
          /新增|新建|启动|启用|停止|切换设备|断开|重连|重启|关机|开启|激光开关|打开激光|关闭激光|disconnect|reconnect|restart|power off|create|shutdown/i.test(target)) {
        throw new Error('前置准备禁止此操作：' + (target || type))
      }
      if (visual && preIndex === sensorIndex) {
        if (type !== 'Tap') throw new Error('连接准备仅允许点击已核对的应用内控件。')
        return visual.before(args.locate, signal)
      }
      if (type !== 'Tap') return
      if (!target.trim()) throw new Error('准备操作缺少明确目标。')
      // A device row can include a status like “未连接” next to its IP.
      const connect = /(?<!未|已)连接|\bconnect\b/i.test(target)
      if (preIndex !== sensorIndex) {
        if (connect) throw new Error('当前准备目标未授权连接设备。')
        return
      }
      if (connected) throw new Error('本次已发起连接，请等待结果，不重复操作。')
      const addresses = target.match(/(?:\d{1,3}\.){3}\d{1,3}/g) ?? []
      if (addresses.some(ip => ip !== sensor.ip)) throw new Error('操作目标与授权的传感器 IP 不一致。')
      if (connect && !selected && !addresses.length) throw new Error('无法确认已选择目标传感器 ' + sensor.ip)
      await checkPeer(signal, false)
      if (connect) connected = true
      else selected = addresses.includes(sensor.ip)
    },
    async after(step) {
      if (sensor && step.preIndex === sensorIndex + 1) {
        if (visual) await visual.after(step.signal)
        else await checkPeer(step.signal, true)
      }
    },
  }
}

<template>
  <el-dialog
    v-model="visible"
    class="node-connection"
    title="接入执行节点"
    :width="android ? 'min(480px, 94vw)' : 'min(440px, 94vw)'"
    append-to-body
    align-center
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    @close="reveal = false"
    @closed="$emit('closed')"
  >
    <div ref="content" class="connection-body">
      <div class="node-summary">
        <strong>{{ node.name }}</strong>
        <el-tag size="small" :type="status.type">{{ status.label }}</el-tag>
        <span class="node-version" :title="node.agent_version">
          {{ android ? 'Android' : options[0].host }} · {{ node.agent_version ? '节点上报 ' : '' }}{{ nodeVersion(node) }}
        </span>
      </div>
      <p v-if="!node.is_enabled" class="warning" role="alert">节点已停用，请先启用节点。</p>
      <p v-else-if="node.platform === 'windows' && !node.windows_launch" class="warning">
        请先编辑节点，选择项目并填写软件启动路径。当前仅可使用心跳命令。
      </p>
      <section v-else class="download-area">
        <p v-if="android">在连接手机的电脑上运行。手机需开启 USB 调试，并允许电脑调试。</p>
        <p v-else-if="heartbeat">此节点仅上报心跳。测试 Android 应用时，请将测试平台设为 Android。</p>
        <p v-else>在测试电脑双击运行，自动绑定此节点并读取启动配置。</p>
        <div class="download-actions">
          <el-button v-for="host in hosts" :key="host" :icon="Download" type="primary"
            :loading="downloading === host" :disabled="busy" @click="download(host)">
            {{ runnerDownloadLabel(host, versions[host]) }}
          </el-button>
        </div>
        <p v-if="downloading || downloadHint" role="status">{{ downloading ? '正在准备执行器…' : downloadHint }}</p>
        <p v-if="hosts.includes('linux')">Linux 版请先解压 .tar 文件，再运行其中的程序。</p>
        <p class="download-note">适用于 x64。请在 30 分钟内首次启动，文件仅供本节点使用，请勿转发。</p>
        <p v-if="localPlatform" class="warning">其他电脑使用时，请先通过平台的局域网地址打开本页再下载。</p>
      </section>

      <div v-if="!downloadOnly" class="command-bar">
        <el-button link class="more-toggle" :aria-expanded="expanded" @click="toggleDetails">
          {{ expanded ? '收起手动接入' : '手动接入与凭证' }}
          <el-icon class="el-icon--right"><ArrowUp v-if="expanded" /><ArrowDown v-else /></el-icon>
        </el-button>
        <p v-if="expanded && android && !node.android_serial" class="warning">手动接入需先在节点设置中填写 ADB 序列号。下载版可自动识别。</p>
        <div v-else-if="expanded" class="command-actions">
          <el-button v-for="option in options" :key="option.shell" type="primary"
            :plain="option.shell === 'bash' && android" :data-shell="option.shell"
            :icon="copied === option.shell ? Check : CopyDocument"
            :loading="copying === option.shell" :disabled="busy || !node.is_enabled"
            @click="copy(option.shell)">
            {{ copied === option.shell ? '已复制' : '复制' }} {{ option.terminal }} 命令
          </el-button>
        </div>
      </div>

      <section v-if="expanded" class="connection-help" aria-label="更多选项">
        <p role="status">{{ copiedShell ? '命令已复制，请在测试主机运行。' : '手动命令仅限使用一次，10 分钟内有效。' }}</p>
        <div class="connection-address">
          <span>{{ heartbeat ? '心跳地址' : '平台地址' }}</span>
          <code>{{ address }}</code>
          <el-button link type="primary" :disabled="busy" aria-live="polite" @click="copy('address')">
            {{ copied === 'address' ? '已复制地址' : '复制地址' }}
          </el-button>
        </div>
        <p v-if="localPlatform" class="warning">远程接入时，请用测试主机能访问的域名或 IP 打开本页再复制。</p>

        <div class="credential-row">
          <span>节点凭证</span>
          <template v-if="credential">
            <code>{{ reveal ? credential : '••••••••••••' }}</code>
            <el-button link :icon="reveal ? Hide : View" :aria-label="reveal ? '隐藏凭证' : '显示凭证'"
              @click="reveal = !reveal" />
            <el-button link type="primary" :disabled="busy" aria-live="polite" @click="copy('credential')">
              {{ copied === 'credential' ? '已复制凭证' : '复制凭证' }}
            </el-button>
          </template>
          <template v-else>
            <span class="credential-info">命令已自动携带</span>
            <el-button link type="primary" :loading="rotating" :disabled="busy" @click="$emit('rotate')">更换凭证</el-button>
          </template>
        </div>
        <p v-if="credential" class="warning" role="status">长期凭证仅本次可见。如需手动部署，请在关闭前复制保存。</p>

        <details v-if="!android || node.android_serial">
          <summary>{{ heartbeat ? '心跳说明' : '首次安装与启动' }}</summary>
          <p v-if="heartbeat">在 {{ options[0].terminal }} 中运行命令。节点每 30 秒发送一次心跳，不执行测试任务。</p>
          <ol v-else>
            <li>安装 Node.js 22.12 或更高版本，在 <code>automation_runner</code> 目录运行 <code>npm ci</code>。</li>
            <li v-if="android">运行 <code>adb devices</code>，确认 <code>{{ node.android_serial }}</code> 状态为 <code>device</code>，并已安装 <code>{{ node.android_package }}</code>。</li>
            <li v-else>在「自动执行 → 新建任务」选择项目和节点，下载 <code>automation-node.json</code> 到上述目录。切换用例版本无需重新下载。</li>
            <li>复制命令，粘贴到测试主机的对应终端运行。若找不到执行器，请进入上述目录或设置 <code>AUTOMATION_RUNNER_DIR</code>。</li>
          </ol>
          <p v-if="!heartbeat">模型由「系统设置 → AI 模型管理」统一配置，切换后下次领取任务时生效。</p>
          <p>按 Ctrl+C 或关闭终端停止，约 90 秒后节点显示离线。</p>
        </details>
      </section>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, Check, CopyDocument, Download, Hide, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createExecutionNodeTicket, getNodeRunnerVersions, prepareNodeRunner } from '@/api/executionNodes'
import { runnerDownloadError, startRunnerDownload } from './runnerDownload'
import { nodeCommand } from './nodeCommand'
import { commandOptions, isHeartbeatCommand, nodeVersion, runnerDownloadLabel } from './nodeConnection'

const props = defineProps({
  node: { type: Object, required: true },
  status: { type: Object, required: true },
  credential: { type: String, default: '' },
  rotating: Boolean,
  downloadOnly: Boolean,
})
defineEmits(['closed', 'rotate'])

const visible = ref(true)
const content = ref(null)
const copying = ref('')
const copied = ref('')
const expanded = ref(false)
const reveal = ref(false)
const downloading = ref('')
const downloadHint = ref('')
const busy = computed(() => props.rotating || !!copying.value || !!downloading.value)
const hosts = computed(() => props.node.platform === 'android' ? ['windows', 'linux'] : [props.node.platform])
const versions = ref({})
let versionRequest = 0

watch([() => props.node.id, () => props.node.platform, () => props.node.is_enabled], async ([id]) => {
  const request = ++versionRequest
  versions.value = {}
  if (!props.node.is_enabled) return
  try {
    const result = await getNodeRunnerVersions(id)
    if (request === versionRequest) versions.value = result
  } catch {
    // Keep downloads available with an older server that has no version endpoint.
  }
}, { immediate: true })

async function download(host) {
  if (busy.value) return
  const id = props.node.id
  downloading.value = host
  downloadHint.value = ''
  try {
    const { download_code, version } = await prepareNodeRunner(id, host)
    if (id !== props.node.id) return
    versionRequest++
    if (version !== undefined) versions.value[host] = version
    startRunnerDownload(id, host, download_code, message => {
      downloadHint.value = ''
      ElMessage.error(message)
    })
    downloadHint.value = '已向浏览器请求下载，可按 Ctrl+J 查看进度。'
  } catch (error) {
    if (error.response?.status !== 401) ElMessage.error(runnerDownloadError(error))
  } finally { downloading.value = '' }
}
const android = computed(() => props.node.platform === 'android')
const heartbeat = computed(() => isHeartbeatCommand(props.node))
const options = computed(() => commandOptions(props.node))
const copiedShell = computed(() => options.value.find(option => option.shell === copied.value))
const origin = window.location.origin
const address = computed(() => heartbeat.value ? origin + '/api/automation/heartbeat/' : origin)
const localPlatform = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
let copiedTimer

watch(() => props.credential, secret => {
  reveal.value = false
  copied.value = ''
  if (secret) expanded.value = true
}, { immediate: true })

function toggleDetails() {
  expanded.value = !expanded.value
  reveal.value = false
}

async function copy(action) {
  if (busy.value) return
  const command = action !== 'address' && action !== 'credential'
  if (command && !props.node.is_enabled) return
  copying.value = action
  copied.value = ''
  try {
    let value
    if (command) {
      const node = props.node
      const { ticket, runner_dir } = await createExecutionNodeTicket(node.id)
      if (!content.value) return
      if (!props.node.is_enabled || node.updated_at !== props.node.updated_at) {
        ElMessage.warning('节点配置已更新，请核对后重新复制。')
        return
      }
      value = nodeCommand(node, ticket, origin, action, runner_dir)
    } else {
      value = action === 'address' ? address.value : props.credential
    }
    if (!await writeClipboard(value)) {
      ElMessage.error('复制失败，请允许浏览器访问剪贴板后重试。')
      return
    }
    copied.value = action
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => { copied.value = '' }, 2500)
  } catch {
    ElMessage.error('无法生成接入命令，请检查节点状态后重试。')
  } finally {
    copying.value = ''
  }
}

async function writeClipboard(value) {
  try {
    await navigator.clipboard.writeText(value)
    return true
  } catch {
    // On HTTP deployments the fallback must stay inside the dialog's focus trap.
    const field = document.createElement('textarea')
    const focused = document.activeElement
    field.value = value
    field.readOnly = true
    field.style.cssText = 'position:fixed;left:0;top:0;opacity:0;'
    content.value.append(field)
    try {
      field.select()
      return document.execCommand('copy')
    } catch {
      return false
    } finally {
      field.remove()
      focused?.focus({ preventScroll: true })
    }
  }
}

onBeforeUnmount(() => clearTimeout(copiedTimer))
</script>

<style scoped>
.connection-body {
  max-height: calc(100dvh - 110px);
  overflow-y: auto;
  overflow-wrap: anywhere;
  line-height: 1.6;
  font-size: 13px;
}
.node-summary, .command-bar, .command-actions, .connection-address, .credential-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.node-summary, .command-bar { flex-wrap: wrap; }
.node-summary strong { color: var(--el-text-color-primary); font-size: 15px; }
.node-version { margin-left: auto; color: var(--el-text-color-regular); }
.connection-body p { margin: 6px 0 0; }
.download-area { margin-top: 15px; border-top: 1px solid var(--el-border-color-lighter); padding-top: 8px; }
.download-actions { display: flex; gap: 10px; margin: 16px 0 10px; flex-wrap: wrap; }
.download-actions .el-button { margin: 0; flex: 1; }
.download-note { font-size: 12px; color: var(--el-text-color-secondary); }
.command-bar { margin-top: 20px; justify-content: space-between; }
.command-actions { margin-left: auto; flex-wrap: wrap; justify-content: flex-end; }
.command-actions .el-button, .credential-row .el-button { margin: 0; }
.more-toggle { font-size: 13px; }
.connection-help { margin-top: 16px; border-top: 1px solid var(--el-border-color-lighter); }
.connection-address, .credential-row { margin-top: 12px; }
.connection-body code { font-family: Consolas, monospace; }
.connection-address code, .credential-row code, .credential-info { flex: 1; min-width: 0; }
.connection-address code, .credential-row code { user-select: all; }
.connection-help .el-button { font-size: 13px; }
.warning { color: var(--el-color-warning-dark-2); }
details { margin-top: 12px; }
summary { cursor: pointer; }
ol { margin: 6px 0 0; padding-left: 20px; }
li + li { margin-top: 4px; }
@media (max-width: 480px) {
  .command-actions:has(button + button) { width: 100%; order: -1; }
  .command-actions:has(button + button) .el-button { width: 100%; }
  .connection-address { flex-wrap: wrap; justify-content: space-between; gap: 4px; }
  .connection-address code { order: 1; flex-basis: 100%; }
}
</style>

<template>
  <div class="notification-settings">
    <section class="settings-panel channel-panel" aria-labelledby="notification-channels-title">
      <div class="panel-header channel-header">
        <h2 id="notification-channels-title">通知渠道</h2>
        <el-button type="primary" :icon="Plus" :disabled="!routes" @click="openDeviceEditor()">
          添加通知类型
        </el-button>
      </div>

      <el-alert v-if="deviceLoadError" type="error" :closable="false" show-icon>
        <template #title>通知渠道加载失败 <el-button link type="primary" @click="fetchDevices">重试</el-button></template>
      </el-alert>
      <el-table v-loading="loadingDevices" :data="deviceRows" row-key="id" class="device-table" border stripe scrollbar-always-on>
        <el-table-column prop="name" label="通知名称" min-width="200" align="center" show-overflow-tooltip />
        <el-table-column label="通知设备" width="156" align="center">
          <template #default="{ row }">
            <div class="device-name">
              <el-icon :class="row.device" aria-hidden="true"><component :is="row.icon" /></el-icon>
              <strong>{{ row.label }}</strong>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="通知类型" min-width="240" align="center">
          <template #default="{ row }">
            <div v-if="row.events.length" class="device-events">
              <el-tag
                v-for="event in row.events"
                :key="event"
                size="small"
                effect="plain"
              >
                {{ eventLabels[event] }}
              </el-tag>
            </div>
            <span v-else class="muted">未添加</span>
          </template>
        </el-table-column>
        <el-table-column label="配置状态" width="105" align="center">
          <template #default="{ row }">
            <span :title="row.configured ? undefined : '请先配置 Webhook 地址'">
              <el-switch
                :model-value="row.configured && row.enabled !== false"
                :loading="togglingRoute === row.id"
                :disabled="!row.configured || !!togglingRoute || savingDevice"
                :aria-label="`${row.name}启用状态`"
                inline-prompt
                active-text="启用"
                inactive-text="停用"
                :width="52"
                @change="toggleDevice(row, $event)"
              />
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="165" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDeviceEditor(row)">配置</el-button>
            <el-button
              link
              type="primary"
              :loading="testingDevice === row.id"
              :disabled="!row.configured || !!testingDevice"
              @click="testDevice(row)"
            >
              {{ row.device === 'platform' ? '测试通知' : '测试连接' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="settings-panel preview-panel" aria-labelledby="notification-preview-title">
      <div class="panel-header">
        <div>
          <h2 id="notification-preview-title">通知内容预览</h2>
          <p>以下为文案示例；实际通知会填入操作所属项目、库、版本和真实内容。</p>
        </div>
      </div>
      <div class="preview-list" @click="openPreviewCase">
        <div class="preview-scope">
          <el-icon aria-hidden="true"><FolderOpened /></el-icon>
          <span>智能焊接系统 · 执行库 · v1.0.10-客户端自测</span>
        </div>
        <div v-for="example in previewExamples" :key="example.id" class="preview-row">
          <el-tag size="small" effect="plain">{{ example.label }}</el-tag>
          <div class="preview-content">
            <span v-html="example.html" />
          </div>
        </div>
      </div>
    </section>

    <TestCaseForm
      v-if="previewCaseId"
      v-model:visible="previewCaseVisible"
      :mode="previewCaseMode"
      :test-case-id="previewCaseId"
      append-to-body
      @update:mode="previewCaseMode = $event"
      @close="previewCaseId = null"
    />

    <el-dialog
      v-model="deviceDialog"
      :title="deviceDraft.id ? '配置通知渠道' : '添加通知类型'"
      width="min(540px, calc(100vw - 32px))"
      append-to-body
      :z-index="3100"
      :close-on-click-modal="!savingDevice"
      :close-on-press-escape="!savingDevice"
      :show-close="!savingDevice"
    >
      <el-form :model="deviceDraft" label-position="top" @submit.prevent>
        <el-form-item label="通知名称" required>
          <el-input v-model="deviceDraft.name" maxlength="60" placeholder="例如：回归测试群" />
          <span class="field-note">用于区分配置用途，不会写入推送消息。</span>
        </el-form-item>
        <el-form-item label="通知设备">
          <el-select v-model="deviceDraft.device" :teleported="false" :disabled="!!deviceDraft.id" placeholder="选择通知设备" @change="resetDeviceWebhook">
            <el-option v-for="device in notificationChannels" :key="device.platform" :label="device.label" :value="device.platform" />
          </el-select>
        </el-form-item>
        <el-form-item label="通知类型">
          <el-select
            v-model="deviceDraft.events"
            :teleported="false"
            :disabled="!deviceDraft.device"
            multiple
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="3"
            placeholder="选择用例操作触发的通知"
          >
            <el-option v-for="(label, event) in eventLabels" :key="event" :label="label" :value="event" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="editedChannel?.settingKey" label="机器人 Webhook 地址">
          <el-input
            v-model="deviceDraft.webhook"
            type="password"
            show-password
            :disabled="deviceDraft.clearWebhook"
            :placeholder="currentDevice?.configured ? '留空保留已保存的地址' : editedChannel.placeholder"
          />
          <code class="webhook-example">{{ editedChannel.example }}</code>
          <el-checkbox v-if="currentDevice?.configured" v-model="deviceDraft.clearWebhook">
            清除已保存的 Webhook
          </el-checkbox>
        </el-form-item>
        <p v-else-if="editedChannel" class="platform-description">
          通过右上角通知铃铛发给项目负责人和成员。个人任务分配提醒照常发送。
        </p>
      </el-form>
      <template #footer>
        <el-button :disabled="savingDevice" @click="deviceDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!canSaveDevice" :loading="savingDevice" @click="saveDevice">保存</el-button>
      </template>
    </el-dialog>

  </div>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { FolderOpened, Plus } from '@element-plus/icons-vue'
import api from '@/api'
import { getNotificationChannel, notificationChannels } from '@/composables/notificationChannels'
import TestCaseForm from '../testcases/TestCaseForm.vue'

const eventLabels = {
  status: '执行状态',
  edit: '用例编辑',
  import: '批量导入',
  delete: '用例删除',
  assign: '用例分配',
  comment: '成员备注',
  export: '用例导出',
  create: '用例创建',
}
const exampleCaseId = 8959
const caseLink = `<a href="/testcases/${exampleCaseId}">${exampleCaseId}</a>`
const previewCaseId = ref(null)
const previewCaseVisible = ref(false)
const previewCaseMode = ref('view')

function openPreviewCase(event) {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  const link = event.target.closest('a')
  if (link?.getAttribute('href') !== `/testcases/${exampleCaseId}`) return

  event.preventDefault()
  previewCaseId.value = exampleCaseId
  previewCaseMode.value = 'view'
  previewCaseVisible.value = true
}

const previewExamples = [
  { id: 'status', label: '执行状态', html: `用户 <strong>[测试用户]</strong> 将 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例执行状态由 <strong>[PEND-待执行]</strong> 修改为 <strong>[PASS-通过]</strong>。` },
  { id: 'edit', label: '用例编辑', html: `用户 <strong>[测试用户]</strong> 编辑了 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例。` },
  { id: 'import', label: '批量导入', html: '用户 <strong>[测试用户]</strong> 批量导入了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
  { id: 'bulk-delete', label: '批量删除', html: '用户 <strong>[测试用户]</strong> 批量删除了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
  { id: 'single-delete', label: '单条删除', html: `用户 <strong>[测试用户]</strong> 删除了 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例。` },
  { id: 'assign', label: '用例分配', html: '用户 <strong>[测试用户]</strong> 将本版本测试用例 <strong>[3 条]</strong> 分配给 <strong>[测试成员 A、测试成员 B]</strong>。' },
  { id: 'comment', label: '成员备注', html: `用户 <strong>[测试用户]</strong> 备注了 ID 为 [${caseLink}]、用例标题为 <strong>[未授权APP 升级]</strong> 的测试用例。备注内容：<strong>[这是通知样式测试，不会写入用例。]</strong>` },
  { id: 'export', label: '用例导出', html: '用户 <strong>[测试用户]</strong> 批量导出了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
]
const routes = ref(null)
const loadingDevices = ref(false)
const deviceLoadError = ref(false)
const testingDevice = ref('')
const togglingRoute = ref('')
const deviceDialog = ref(false)
const savingDevice = ref(false)
const deviceDraft = ref({ id: '', device: '', events: [], name: '', webhook: '', clearWebhook: false })
const deviceRows = computed(() => (routes.value || []).map(route => ({
  ...getNotificationChannel(route.device),
  ...route,
})))
const editedChannel = computed(() => getNotificationChannel(deviceDraft.value.device))
const currentDevice = computed(() => routes.value?.find(route => route.id === deviceDraft.value.id))
const canSaveDevice = computed(() => Boolean(deviceDraft.value.device && deviceDraft.value.name.trim())
  && !togglingRoute.value && (Boolean(deviceDraft.value.id) || deviceDraft.value.events.length > 0))

const fetchDevices = async () => {
  loadingDevices.value = true
  deviceLoadError.value = false
  try {
    routes.value = await api.get('system/settings/notification-channels/')
  } catch {
    deviceLoadError.value = true
  } finally {
    loadingDevices.value = false
  }
}

const openDeviceEditor = row => {
  deviceDraft.value = {
    id: row?.id || '',
    device: row?.device || '',
    events: row ? [...row.events] : [],
    name: row?.name || '',
    webhook: '',
    clearWebhook: false,
  }
  deviceDialog.value = true
}

const resetDeviceWebhook = () => {
  Object.assign(deviceDraft.value, { webhook: '', clearWebhook: false })
}

const toggleDevice = async (row, enabled) => {
  if (!row.configured || togglingRoute.value || savingDevice.value) return
  togglingRoute.value = row.id
  try {
    const state = await api.patch('system/settings/notification-channels/', { id: row.id, enabled })
    routes.value = routes.value.map(route => route.id === state.id ? { ...route, enabled: state.enabled } : route)
  } catch (error) {
    ElMessage.error(error.response?.data?.error || '更新通知渠道状态失败')
  } finally {
    togglingRoute.value = ''
  }
}

const saveDevice = async () => {
  if (savingDevice.value || !canSaveDevice.value) return
  const { id, device, events, name, webhook, clearWebhook } = deviceDraft.value
  const payload = { device, events, name: name.trim() }
  if (id) payload.id = id
  if (editedChannel.value?.settingKey && (clearWebhook || webhook.trim())) {
    payload.webhook_url = clearWebhook ? '' : webhook.trim()
  }

  savingDevice.value = true
  try {
    routes.value = await api.post('system/settings/notification-channels/', payload)
    deviceDialog.value = false
    ElMessage.success('通知设备已保存')
  } catch (error) {
    ElMessage.error(error.response?.data?.error || '保存通知设备失败')
  } finally {
    savingDevice.value = false
  }
}

const testDevice = async row => {
  if (testingDevice.value || !row.configured) return
  testingDevice.value = row.id
  try {
    await api.post('system/settings/test_webhook/', { route_id: row.id })
    if (row.device === 'platform') window.dispatchEvent(new Event('notification-updated'))
    ElMessage.success(row.device === 'platform' ? '测试通知已发送到右上角铃铛' : '测试通知已发送，请在群内查看')
  } catch (error) {
    ElMessage.error(error.response?.data?.error || '测试通知发送失败')
  } finally {
    testingDevice.value = ''
  }
}

onMounted(fetchDevices)
</script>

<style scoped>
.notification-settings {
  --settings-text: #1f3047;
  --settings-muted: #5e6e83;
  --settings-line: #e4eaf2;
  --settings-tint: #f7f9fc;
  container: notification-settings / inline-size;
  padding-bottom: 24px;
}

.settings-panel {
  min-width: 0;
  border: 1px solid var(--settings-line);
  border-radius: 8px;
  background: #fff;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 13px 16px;
  border-bottom: 1px solid var(--settings-line);
  border-radius: 8px 8px 0 0;
  background: var(--settings-tint);
}

.panel-header h2 {
  margin: 0;
  color: var(--settings-text);
  font-size: 16px;
  font-weight: 650;
  line-height: 1.4;
}

.panel-header p {
  margin: 3px 0 0;
  color: var(--settings-muted);
  font-size: 12px;
  line-height: 1.45;
}

.device-name,
.device-events {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.device-events {
  flex-wrap: wrap;
}

.device-table {
  width: 100%;
  --el-table-header-bg-color: #f8f8f9;
  --el-table-header-text-color: #515a6e;
}

.device-name {
  min-height: 40px;
}

.device-name .el-icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 32px;
  height: 32px;
  border-radius: 7px;
  background: #edf4fe;
  color: #2864ab;
  font-size: 18px;
}

.device-name .wecom {
  background: #e7f8ee;
  color: #087946;
}

.device-name strong {
  color: var(--settings-text);
}

.muted {
  margin: 0;
  color: var(--settings-muted);
  font-size: 12px;
}

.device-events {
  gap: 5px;
  padding-block: 3px;
}

.device-events :deep(.el-tag) {
  max-width: 100%;
}

.device-events :deep(.el-tag__content) {
  overflow: hidden;
  text-overflow: ellipsis;
}

.field-note {
  margin-top: 4px;
  color: #53647a;
  font-size: 12px;
  line-height: 1.5;
}

.webhook-example {
  display: block;
  width: 100%;
  margin-top: 6px;
  overflow-wrap: anywhere;
  color: #53647a;
  font-size: 12px;
  line-height: 1.5;
}

.preview-panel {
  margin-top: 14px;
}

.preview-list {
  padding: 12px 16px 4px;
}

.preview-scope {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 7px 9px;
  border-radius: 5px;
  background: #f0f5fb;
  color: #465c77;
  font-size: 12px;
}

.preview-row {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--settings-line);
}

.preview-content {
  color: #344054;
  font-size: 13px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.preview-content :deep(a) {
  color: #205eaa;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.preview-row:last-child {
  border-bottom: 0;
}

.platform-description {
  margin: 0 0 12px;
  color: #5e6e83;
  font-size: 13px;
  line-height: 1.6;
}

@container notification-settings (max-width: 440px) {
  .panel-header,
  .preview-list {
    padding-inline: 12px;
  }

  .preview-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }

  .preview-row > :deep(.el-tag) {
    justify-self: start;
  }
}
</style>

<template>
  <div class="notification-settings">
    <header class="page-header" aria-labelledby="notification-settings-title">
      <div>
        <h1 id="notification-settings-title">通知设置</h1>
        <p>下方七类用例操作按开关设置推送；单条新建用例沿用现有通知规则。</p>
      </div>
      <el-button :icon="Setting" @click="openNotificationTypes">配置通知类型</el-button>
    </header>

    <section class="channel-panel" aria-labelledby="notification-channels-title">
      <div class="panel-header">
        <div>
          <h2 id="notification-channels-title">通知渠道</h2>
          <p>可为每个渠道单独保存配置和测试连接。</p>
        </div>
      </div>

      <div class="channel-list">
        <article
          v-for="channel in notificationChannels"
          :key="channel.platform"
          class="channel-row"
          :class="channel.platform"
          v-loading="loadingChannel === channel.platform"
        >
          <div class="channel-identity">
            <div class="channel-icon" aria-hidden="true">
              <component :is="channel.icon" />
            </div>
            <div>
              <h3>{{ channel.label }}</h3>
              <p>{{ channel.description }}</p>
            </div>
          </div>

          <el-form :model="form" class="channel-form" @submit.prevent>
            <el-form-item label="机器人 Webhook 地址" class="webhook-field">
              <el-input
                v-model="form[channel.platform]"
                :placeholder="channel.placeholder"
                type="password"
                show-password
                clearable
              />
              <div class="help-row">
                <span>留空则不推送通知</span>
                <el-collapse class="webhook-example">
                  <el-collapse-item name="example">
                    <template #title>查看地址格式</template>
                    <code>{{ channel.example }}</code>
                  </el-collapse-item>
                </el-collapse>
              </div>
            </el-form-item>
          </el-form>

          <div class="channel-state">
            <el-tag :type="getNotificationChannelState(form[channel.platform]).type" effect="light" round>
              {{ getNotificationChannelState(form[channel.platform]).label }}
            </el-tag>
          </div>

          <div class="channel-actions">
            <el-button type="primary" :loading="loadingChannel === channel.platform" @click="saveSettings(channel)">
              保存配置
            </el-button>
            <el-button
              type="primary"
              plain
              :disabled="!form[channel.platform]?.trim()"
              :loading="loadingChannel === channel.platform"
              @click="testWebhook(channel)"
            >
              测试连接
            </el-button>
          </div>
        </article>
      </div>
    </section>

    <section class="event-panel" aria-labelledby="notification-types-title">
      <div class="panel-header event-header">
        <div>
          <h2 id="notification-types-title">通知类型</h2>
          <p>选择已配置的企业微信、飞书群机器人需要接收的消息。</p>
        </div>
        <span class="event-count">已启用 {{ enabledCount }} / {{ eventTypes.length }}</span>
      </div>
      <div class="event-grid">
        <div v-for="event in eventTypes" :key="event.key" class="event-card" :class="{ disabled: !preferences[event.key] }">
          <span class="event-icon">{{ event.short }}</span>
          <div>
            <strong>{{ event.label }}</strong>
            <p>{{ event.description }}</p>
            <span class="event-state">{{ preferences[event.key] ? '已启用' : '已关闭' }}</span>
          </div>
        </div>
      </div>
    </section>

    <section class="event-panel preview-panel" aria-labelledby="notification-preview-title">
      <div class="panel-header">
        <div>
          <h2 id="notification-preview-title">通知内容预览</h2>
          <p>以下为文案示例；实际通知会填入操作所属项目、库、版本和真实内容。</p>
        </div>
      </div>
      <div class="preview-list">
        <div v-for="example in previewExamples" :key="example.id" class="preview-row" :class="{ disabled: !preferences[example.key] }">
          <el-tag size="small" effect="plain">{{ example.label }}</el-tag>
          <div class="preview-content">
            <div class="preview-scope">[智能焊接系统 · 执行库 · v1.0.10-客户端自测]</div>
            <span v-html="example.html" />
            <div v-if="!preferences[example.key]" class="preview-disabled">此类型已关闭，不再向群机器人推送</div>
          </div>
        </div>
      </div>
    </section>

    <el-drawer v-model="notificationDrawer" title="通知类型配置" size="420px" :destroy-on-close="false">
      <p class="drawer-description">关闭后不再向已配置的企业微信、飞书群机器人推送该类消息。单条与批量删除共用一个开关；单条新建用例沿用现有通知规则。</p>
      <div v-for="event in eventTypes" :key="event.key" class="preference-row">
        <div><strong>{{ event.label }}</strong><p>{{ event.description }}</p></div>
        <el-switch v-model="draftPreferences[event.key]" :aria-label="`${event.label}通知`" />
      </div>
      <template #footer>
        <div class="drawer-footer">
          <span>已选择 {{ selectedDraftCount }} 项</span>
          <el-button @click="notificationDrawer = false">取消</el-button>
          <el-button type="primary" :loading="savingPreferences" @click="saveNotificationTypes">保存设置</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Setting } from '@element-plus/icons-vue'
import api from '@/api'
import { getNotificationChannelState, notificationChannels } from '@/composables/notificationChannels'

const loadingChannel = ref('')
const eventTypes = [
  { key: 'status', label: '执行状态', short: '状', description: '用例执行状态发生变更' },
  { key: 'edit', label: '用例编辑', short: '编', description: '用例内容被修改' },
  { key: 'import', label: '批量导入', short: '入', description: '按模块汇总导入数量' },
  { key: 'delete', label: '用例删除', short: '删', description: '单条与批量删除' },
  { key: 'assign', label: '用例分配', short: '分', description: '执行任务分配给成员' },
  { key: 'comment', label: '成员备注', short: '注', description: '成员新增用例备注' },
  { key: 'export', label: '用例导出', short: '出', description: '按模块汇总导出数量' },
]
const defaults = Object.fromEntries(eventTypes.map(event => [event.key, true]))
const preferences = ref({ ...defaults })
const draftPreferences = ref({ ...defaults })
const notificationDrawer = ref(false)
const savingPreferences = ref(false)
const enabledCount = computed(() => eventTypes.filter(event => preferences.value[event.key]).length)
const selectedDraftCount = computed(() => eventTypes.filter(event => draftPreferences.value[event.key]).length)
const caseLink = '<a href="/testcases/8959">8959</a>'
const previewExamples = [
  { id: 'status', key: 'status', label: '执行状态', html: `用户 <strong>[测试用户]</strong> 将 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例执行状态由 <strong>[PEND-待执行]</strong> 修改为 <strong>[PASS-通过]</strong>。` },
  { id: 'edit', key: 'edit', label: '用例编辑', html: `用户 <strong>[测试用户]</strong> 编辑了 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例。` },
  { id: 'import', key: 'import', label: '批量导入', html: '用户 <strong>[测试用户]</strong> 批量导入了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
  { id: 'bulk-delete', key: 'delete', label: '批量删除', html: '用户 <strong>[测试用户]</strong> 批量删除了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
  { id: 'single-delete', key: 'delete', label: '单条删除', html: `用户 <strong>[测试用户]</strong> 删除了 ID 为 [${caseLink}]、模块名称为 <strong>[平板授权认证]</strong> 的测试用例。` },
  { id: 'assign', key: 'assign', label: '用例分配', html: '用户 <strong>[测试用户]</strong> 将本版本测试用例 <strong>[3 条]</strong> 分配给 <strong>[测试成员 A、测试成员 B]</strong>。' },
  { id: 'comment', key: 'comment', label: '成员备注', html: `用户 <strong>[测试用户]</strong> 备注了 ID 为 [${caseLink}]、用例标题为 <strong>[未授权APP 升级]</strong> 的测试用例。备注内容：<strong>[这是通知样式测试，不会写入用例。]</strong>` },
  { id: 'export', key: 'export', label: '用例导出', html: '用户 <strong>[测试用户]</strong> 批量导出了模块名称为 <strong>[平板授权认证（共 2 条）、设备连接（共 1 条）]</strong> 的测试用例。' },
]
const form = ref({
  wecom: '',
  feishu: '',
})

const fetchSettings = async () => {
  try {
    const res = await api.get('system/settings/')
    // Handle pagination if present, or list
    const settings = res.results || res
    
    if (Array.isArray(settings)) {
      notificationChannels.forEach(channel => {
        const setting = settings.find(item => item.key === channel.settingKey)
        form.value[channel.platform] = setting?.value || ''
      })
    }
  } catch (error) {
    console.error('Failed to fetch settings:', error)
    // api interceptor handles 401/errors usually, but we catch here too
  }
}

const fetchNotificationTypes = async () => {
  try {
    const saved = await api.get('system/settings/notification-types/')
    preferences.value = { ...defaults, ...saved }
  } catch (error) {
    console.error('Failed to load notification types:', error)
    ElMessage.error('通知类型设置加载失败')
  }
}

const openNotificationTypes = () => {
  draftPreferences.value = { ...preferences.value }
  notificationDrawer.value = true
}

const saveNotificationTypes = async () => {
  savingPreferences.value = true
  try {
    const saved = await api.post('system/settings/notification-types/', draftPreferences.value)
    preferences.value = { ...defaults, ...saved }
    notificationDrawer.value = false
    ElMessage.success('通知类型设置已保存')
  } catch (error) {
    console.error('Failed to save notification types:', error)
    ElMessage.error('保存通知类型设置失败')
  } finally {
    savingPreferences.value = false
  }
}

const saveSettings = async channel => {
  loadingChannel.value = channel.platform
  try {
    await api.post('system/settings/update_setting/', {
      key: channel.settingKey,
      value: form.value[channel.platform],
    })
    ElMessage.success(`${channel.label}通知配置已保存`)
  } catch (error) {
    console.error('Failed to save settings:', error)
    ElMessage.error('保存配置失败')
  } finally {
    loadingChannel.value = ''
  }
}

const testWebhook = async channel => {
  loadingChannel.value = channel.platform
  try {
    await api.post('system/settings/test_webhook/', {
      platform: channel.platform,
      webhook_url: form.value[channel.platform],
    })
    ElMessage.success('测试消息发送成功，请在群内查看')
  } catch (error) {
    console.error('Test failed:', error)
    // Error message might be in error.response.data.error or just error.message depending on interceptor
    // The interceptor returns Promise.reject(error), so error is the axios error object.
    const errorMsg = error.response?.data?.error || '测试发送失败'
    ElMessage.error(errorMsg)
  } finally {
    loadingChannel.value = ''
  }
}

onMounted(() => {
  fetchSettings()
  fetchNotificationTypes()
})
</script>

<style scoped>
.notification-settings {
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 0 32px;
}

.channel-identity,
.channel-actions,
.help-row {
  display: flex;
  align-items: center;
}

.page-header h1,
.page-header p,
.panel-header h2,
.panel-header p,
.channel-identity h3,
.channel-identity p {
  margin: 0;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.page-header h1 {
  color: #1f2d3d;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.35;
}

.page-header p,
.panel-header p,
.channel-identity p,
.help-row {
  color: #667085;
  font-size: 12px;
}

.page-header p,
.panel-header p {
  margin-top: 3px;
}

.channel-identity {
  gap: 9px;
}

.channel-icon {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: #07c160;
  color: #fff;
  font-size: 18px;
}

.channel-row.feishu .channel-icon {
  background: #3370ff;
}

.channel-identity h3 {
  color: #1f2d3d;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.45;
}

.channel-identity p {
  margin-top: 2px;
  font-size: 12px;
}

.channel-panel {
  overflow: hidden;
  border: 1px solid #e6ebf1;
  border-radius: 8px;
  background: #fff;
}

.event-panel {
  overflow: hidden;
  margin-top: 18px;
  border: 1px solid #e6ebf1;
  border-radius: 8px;
  background: #fff;
}

.event-header {
  justify-content: space-between;
}

.event-count {
  color: #667085;
  font-size: 12px;
  white-space: nowrap;
}

.event-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  padding: 18px 22px 22px;
}

.event-card {
  display: flex;
  gap: 10px;
  min-height: 94px;
  padding: 14px 12px;
  border: 1px solid #e7edf4;
  border-radius: 6px;
}

.event-card.disabled,
.preview-row.disabled {
  opacity: 0.55;
}

.event-icon {
  display: grid;
  flex: 0 0 32px;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 6px;
  background: #eef5ff;
  color: #409eff;
  font-size: 13px;
  font-weight: 600;
}

.event-card strong,
.preference-row strong {
  color: #25364b;
  font-size: 13px;
}

.event-card p,
.preference-row p {
  margin: 4px 0 0;
  color: #8492a6;
  font-size: 12px;
}

.event-state {
  display: block;
  margin-top: 8px;
  color: #409eff;
  font-size: 11px;
}

.event-card.disabled .event-state {
  color: #98a3b3;
}

.preview-list {
  padding: 4px 22px 12px;
}

.preview-row {
  display: grid;
  grid-template-columns: 90px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  padding: 13px 0;
  border-bottom: 1px solid #edf0f4;
}

.preview-row:last-child {
  border-bottom: 0;
}

.preview-content {
  color: #344054;
  font-size: 13px;
  line-height: 1.7;
}

.preview-content :deep(a) {
  color: #409eff;
  text-decoration: none;
}

.preview-content :deep(a:hover) {
  text-decoration: underline;
}

.preview-scope,
.preview-disabled {
  color: #8a98aa;
  font-size: 11px;
}

.drawer-description {
  margin: 0 0 14px;
  color: #667085;
  font-size: 12px;
  line-height: 1.6;
}

.preference-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-height: 68px;
  padding: 12px 0;
  border-bottom: 1px solid #edf0f4;
}

.drawer-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 9px;
}

.drawer-footer span {
  margin-right: auto;
  color: #667085;
  font-size: 12px;
}

.panel-header {
  display: flex;
  align-items: center;
  min-height: 66px;
  padding: 14px 22px;
  border-bottom: 1px solid #edf0f4;
  background: #fcfdff;
}

.panel-header h2 {
  color: #1f2d3d;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.45;
}

.channel-row {
  display: grid;
  grid-template-columns: 145px minmax(260px, 1fr) auto 178px;
  align-items: center;
  gap: 22px;
  min-height: 146px;
  padding: 20px 22px;
}

.channel-row + .channel-row {
  border-top: 1px solid #edf0f4;
}

.channel-row:hover {
  background: #fcfdff;
}

.channel-form,
.webhook-field {
  min-width: 0;
  margin: 0;
}

.webhook-field :deep(.el-form-item__label) {
  height: auto;
  padding-bottom: 6px;
  color: #475467;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.35;
}

.webhook-field :deep(.el-input__wrapper) {
  min-height: 38px;
  border-radius: 6px;
  box-shadow: 0 0 0 1px #dbe3ec inset;
}

.webhook-field :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #409eff inset, 0 0 0 3px rgb(64 158 255 / 12%);
}

.help-row {
  gap: 8px;
  margin-top: 6px;
  line-height: 1.4;
}

.webhook-example {
  display: inline-block;
  position: relative;
  border: 0;
}

.webhook-example :deep(.el-collapse-item__header) {
  height: 17px;
  border: 0;
  color: #409eff;
  font-size: 12px;
  font-weight: 400;
}

.webhook-example :deep(.el-collapse-item__wrap) {
  position: absolute;
  z-index: 2;
  left: 0;
  width: min(440px, calc(100vw - 80px));
  margin-top: 7px;
  border: 1px solid #e6ebf1;
  border-radius: 6px;
  background: #fff;
  box-shadow: 0 8px 20px rgb(32 56 85 / 12%);
}

.webhook-example :deep(.el-collapse-item__content) {
  padding: 8px;
}

.webhook-example code {
  display: block;
  overflow-wrap: anywhere;
  padding: 7px 8px;
  border-radius: 4px;
  background: #f6f8fb;
  color: #5e6f82;
  font-size: 11px;
  line-height: 1.45;
}

.webhook-example :deep(.el-collapse-item__arrow) {
  margin-left: 3px;
}

.channel-actions {
  justify-content: flex-end;
  gap: 7px;
}

.channel-actions :deep(.el-button) {
  min-width: 82px;
  height: 36px;
  margin-left: 0;
  border-radius: 6px;
}

@media (max-width: 959px) {
  .notification-settings {
    max-width: 760px;
  }

  .channel-row {
    grid-template-columns: 145px minmax(0, 1fr) auto;
  }

  .channel-actions {
    grid-column: 2 / -1;
  }

  .event-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 767px) {
  .notification-settings {
    padding: 18px 0 24px;
  }

  .page-header {
    align-items: flex-start;
    flex-direction: column;
    margin-bottom: 16px;
  }

  .event-grid {
    grid-template-columns: 1fr;
    padding: 14px 16px;
  }

  .preview-list {
    padding-right: 16px;
    padding-left: 16px;
  }

  .preview-row {
    grid-template-columns: 1fr;
    gap: 6px;
  }

  .panel-header,
  .channel-row {
    padding-right: 16px;
    padding-left: 16px;
  }

  .channel-row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 14px;
    padding-top: 18px;
    padding-bottom: 18px;
  }

  .channel-form,
  .channel-actions {
    grid-column: 1 / -1;
  }

  .channel-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .channel-actions :deep(.el-button) {
    width: 100%;
    min-width: 0;
  }
}
</style>

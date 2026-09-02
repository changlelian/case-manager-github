<template>
  <div class="notification-settings">
    <header class="page-header" aria-labelledby="notification-settings-title">
      <div>
        <h1 id="notification-settings-title">通知设置</h1>
        <p>测试用例创建、更新、删除和分配时，将发送至已配置的群机器人渠道。</p>
      </div>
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
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '@/api'
import { getNotificationChannelState, notificationChannels } from '@/composables/notificationChannels'

const loadingChannel = ref('')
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
}

@media (max-width: 767px) {
  .notification-settings {
    padding: 18px 0 24px;
  }

  .page-header {
    margin-bottom: 16px;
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

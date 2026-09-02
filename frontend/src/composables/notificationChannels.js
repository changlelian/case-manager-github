export const notificationChannels = Object.freeze([
  {
    platform: 'wecom',
    label: '企业微信',
    description: '群机器人通知',
    icon: 'ChatDotRound',
    settingKey: 'wecom_webhook',
    title: '企业微信通知设置',
    placeholder: '请输入企业微信群机器人的 Webhook URL',
    helpText: '请输入企业微信机器人的 Webhook URL。如果为空，则不发送通知。',
    example: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx',
  },
  {
    platform: 'feishu',
    label: '飞书',
    description: '群机器人通知',
    icon: 'ChatLineRound',
    settingKey: 'feishu_webhook',
    title: '飞书通知设置',
    placeholder: '请输入飞书群机器人的 Webhook URL',
    helpText: '请输入飞书自定义机器人的 Webhook URL。如果为空，则不发送通知。',
    example: 'https://open.feishu.cn/open-apis/bot/v2/hook/xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx',
  },
])

export const getNotificationChannel = platform => (
  notificationChannels.find(channel => channel.platform === platform)
)

export const getNotificationChannelState = webhookUrl => (
  webhookUrl?.trim()
    ? { label: '已配置', type: 'success' }
    : { label: '未配置', type: 'info' }
)

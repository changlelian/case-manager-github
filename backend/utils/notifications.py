
import logging
import requests
from django.conf import settings
from system_settings.models import SystemSetting

logger = logging.getLogger(__name__)


def _get_webhook_url(setting_key):
    try:
        return SystemSetting.objects.get(key=setting_key).value
    except SystemSetting.DoesNotExist:
        return ''
    except Exception as error:
        logger.error('Error getting %s setting: %s', setting_key, error)
        return ''


def _get_notification_content(user, action_text, target_url=None):
    username = user.first_name if user.first_name else user.username
    user_display = f"{username}用户"
    clean_action_text = ' '.join(action_text.split())
    content_text = f"[{clean_action_text}]({target_url})" if target_url else clean_action_text
    return user_display, content_text


def send_wecom_notification(user, action_text, target_url=None):
    """
    Sends a notification to WeCom via Webhook.
    
    Format:
    [测试用例平台]公告：{user}用户-{action_text}
    
    If target_url is provided, action_text will be a link.
    """
    webhook_url = _get_webhook_url('wecom_webhook')
    if not webhook_url:
        return

    user_display, content_text = _get_notification_content(user, action_text, target_url)
    markdown_content = f"[测试用例平台]公告：{user_display}-{content_text}"
    
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "content": markdown_content
        }
    }
    
    try:
        # Send async or with short timeout to avoid blocking main thread too long
        requests.post(webhook_url, json=payload, timeout=2)
    except Exception as error:
        logger.error('Failed to send WeCom notification: %s', error)


def send_feishu_notification(user, action_text, target_url=None):
    """Send a test-case activity notification to a Feishu custom bot."""
    webhook_url = _get_webhook_url('feishu_webhook')
    if not webhook_url:
        return

    user_display, content_text = _get_notification_content(user, action_text, target_url)
    payload = {
        'msg_type': 'interactive',
        'card': {
            'header': {
                'template': 'blue',
                'title': {'tag': 'plain_text', 'content': '测试用例平台通知'},
            },
            'elements': [{
                'tag': 'div',
                'text': {
                    'tag': 'lark_md',
                    'content': f'**{user_display}** {content_text}',
                },
            }],
        },
    }

    try:
        requests.post(webhook_url, json=payload, timeout=2)
    except Exception as error:
        logger.error('Failed to send Feishu notification: %s', error)


def send_configured_notifications(user, action_text, target_url=None):
    """Send the activity to every external notification channel that is configured."""
    send_wecom_notification(user, action_text, target_url)
    send_feishu_notification(user, action_text, target_url)

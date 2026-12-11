from urllib.parse import parse_qs, urlsplit


WEBHOOK_SETTINGS = {
    'wecom': 'wecom_webhook',
    'dingtalk': 'dingtalk_webhook',
    'feishu': 'feishu_webhook',
}


def validate_webhook_url(device, value):
    if not isinstance(value, str):
        raise ValueError('Webhook 地址必须为文本')
    url = value.strip()
    if not url:
        return ''
    try:
        parts = urlsplit(url)
        host = parts.hostname
        query = parse_qs(parts.query)
        matching_endpoint = {
            'wecom': (
                host == 'qyapi.weixin.qq.com' and parts.path == '/cgi-bin/webhook/send'
                and bool(query.get('key'))
            ),
            'dingtalk': (
                host == 'oapi.dingtalk.com' and parts.path == '/robot/send'
                and bool(query.get('access_token'))
            ),
            'feishu': (
                host in ('open.feishu.cn', 'open.larksuite.com')
                and parts.path.startswith('/open-apis/bot/v2/hook/')
                and bool(parts.path.removeprefix('/open-apis/bot/v2/hook/').strip('/'))
            ),
        }.get(device)
        if (
            parts.scheme == 'https'
            and matching_endpoint
            and parts.netloc.lower() in (host, f'{host}:443')
            and not parts.fragment
            and not any(char.isspace() or char == '\\' for char in url)
        ):
            return url
    except ValueError:
        pass
    raise ValueError('请填写该设备的官方 HTTPS 群机器人 Webhook 地址')


def webhook_payload(device, title, content, *, feishu_title=None):
    if device == 'feishu':
        return {
            'msg_type': 'interactive',
            'card': {
                'header': {'template': 'blue', 'title': {
                    'tag': 'plain_text', 'content': feishu_title or title,
                }},
                'elements': [{'tag': 'div', 'text': {'tag': 'lark_md', 'content': content}}],
            },
        }
    if device == 'dingtalk':
        return {'msgtype': 'markdown', 'markdown': {'title': title, 'text': f'**{title}**\n\n{content}'}}
    return {'msgtype': 'markdown', 'markdown': {'content': f'**{title}**\n{content}'}}


def webhook_result_code(device, result):
    if not isinstance(result, dict):
        return None
    return result.get('code', result.get('StatusCode')) if device == 'feishu' else result.get('errcode')

"""Distinguish a required connection state from a test of the connection itself."""
import re


_CONNECTED = r'(?:已(?:经)?连接|连接成功|已连上|已接通)'
_TARGET = re.compile(
    rf'传感器(?:通讯|通信|连接状态|状态)?(?:[（(]?(?:IP[:：]?)?(?:\d{{1,3}}\.){{3}}\d{{1,3}}[）)]?)?'
    rf'(?:显示|处于|为|是|[:：])?{_CONNECTED}|'
    rf'{_CONNECTED}(?:到|了)?(?:一台)?(?:真实|目标|测试|指定|被测)*传感器', re.I
)


def needs_initial_connection(line):
    """Only searching for or establishing a new sensor connection needs a grant."""
    text = re.sub(r'\s+', '', line)
    if re.fullmatch(r'(?:\d+[、.．])?(?:已连接|连接成功)[。.]?', text):
        return True
    if '传感器' not in text:
        return bool(re.search(r'\bsensors?\b', line, re.I)
                    and re.search(r'\b(?:search|connect|connected)\b', line, re.I)
                    and not re.search(r'\b(?:switch|disconnect|reconnect|not connected)\b', line, re.I))
    if re.search(r'搜索传感器|传感器搜索', text) and not re.search(r'按钮|页面|入口|可见', text):
        return True
    if re.search(r'断开|重连|重新连接|(?:切换|更换)[^，,。；;]{0,12}传感器|掉线|断线', text):
        return False
    return bool(re.search(r'(?<!未)(?:连接|连上|接通)', text)) and not re.fullmatch(
        r'.*(?:页面?|界面|窗口|入口|按钮|菜单)(?:已经?)?(?:可见|显示|打开|加载完成)[。.]?', text
    )


def connection_goal(line, *, legacy=False):
    """Require a positive state for the sensor itself, not another subject on the line."""
    text = re.sub(r'[\s“”「」"‘’\x27]', '', line)
    if re.search(r'是否|不确定|如果|若|无需|禁止|未连接|尚未|不要求|并非|并未', text):
        return False
    matches = _TARGET.findall(text)
    if matches:
        return len(matches) == 1
    # Older pinned-IP cases may describe a completed selection followed by a status.
    return legacy and bool(re.search(
        r'(?:点击|选择|选中)[^。；]{0,16}传感器[。；，,][^。；，,]{0,12}显示' + _CONNECTED, text
    ))


def connection_scope(sensor):
    """Only called for the exact condition approved by the project overview."""
    if sensor.get('mode') != 'skill':
        return (f"只在断开且能唯一确认目标时连接传感器 {sensor['ip']}。"
                '连接后等待状态稳定。')
    target = (f"只允许选择唯一匹配 IP {sensor['ip']} 的已授权测试设备。" if sensor.get('ip')
              else '仅发现一台且能确认是已授权测试设备时才允许连接。发现多台时停止并提示指定目标 IP。')
    return ('按应用 Skill 检查传感器连接。若搜索或连接本身是待测操作，只核对状态。'
            '仅当连接是业务前提时，已连接目标则直接复用，确认断开后才搜索。' + target +
            '核对已选设备，等待连接状态稳定。')


# An observation never cancels an operation elsewhere in the same case.
_CHANGE = re.compile(
    r'断开|断线|掉线|重连|重新连接|(?:切换|更换)[^，。；]{0,12}(?:设备|传感器)|'
    r'通讯测试|通信测试|操作设备|未连接|未连上|连接(?:失败|超时|异常|中断)|'
    r'(?:禁止|无需|不能|不可|不得|不要|不允许|手动|必须)(?:自动|手动)?连接|不连接'
)
_DEVICE_ACTION = re.compile(
    r'(?:点击|单击|双击|按下|打开|进入|触发|执行|进行)(?:右侧|左侧|顶部|菜单中的)?(?:搜索传感器|连接)|'
    r'(?:搜索|扫描|查找)(?:目标|可用|附近的?)传感器|传感器搜索|'
    r'搜索传感器(?:页面|窗口|对话框|弹窗|列表|功能|测试)|连接成功(?:提示|弹窗)|'
    r'(?:建立|发起|尝试|测试|验证)(?:传感器)?连接(?:操作|功能|流程|请求|测试)'
)
_READBACK = re.compile(r'已连接|连接(?:[/、和及与]运行)?(?:状态|情况|标识|指示灯)')
_COMPARE = re.compile(r'保持不变|未改变|未变化|不变|(?:与|和).{0,24}(?:一致|相同)')


def _connection_operation(text):
    """Accept only recognizable observations. Unknown connection references stay check-only."""
    text = re.sub(r'[ \t　“”「」"‘’\x27]', '', text)
    if _CHANGE.search(text) or _DEVICE_ACTION.search(text):
        return True
    for clause in re.split(r'[，,。；;！？\r\n]|<br\s*/?>', text, flags=re.I):
        for label in re.finditer(r'搜索传感器', clause):
            # A toolbar inventory can mention the label without opening the search dialog.
            if not (re.search(r'可见|显示|包含|包括|列出', clause[:label.start()]) or
                    re.match(r'(?:按钮|入口|菜单项|图标)?(?:可见|显示|存在)', clause[label.end():])):
                return True
        remaining = _READBACK.sub('', clause)
        if _COMPARE.search(clause):
            remaining = re.sub(r'(?:传感器|机器人|设备)连接(?=[、/和及与或]|保持|未|不|$)', '', remaining)
        if '连接' in remaining:
            return True
    return False


def check_only_reason(snapshot, goal):
    """Use the reviewed actions and expectations, not the original unedited steps."""
    if _CHANGE.search(goal) or '必须执行' in goal:
        return '前置条件限制了自动连接或要求改变连接状态'
    for field, label in (('title', '用例标题'), ('module', '模块'), ('test_item', '测试项')):
        if _connection_operation(snapshot.get(field) or ''):
            return f'{label}涉及连接操作或连接意图不明确'
    for index, action in enumerate(snapshot.get('actions', []), 1):
        if _connection_operation(action):
            return f'步骤 {index} 涉及连接操作或连接意图不明确'
    for index, expected in enumerate((snapshot.get('expected') or '').splitlines(), 1):
        if _connection_operation(expected):
            return f'第 {index} 条预期涉及连接操作或连接意图不明确'
    return ''

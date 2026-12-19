"""Bound what a beforeEach action may do. Midscene resolves the goal on the live UI."""
import json
import re

from .sensor_intent import connection_scope, needs_initial_connection


NUMBER = re.compile(r'^(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*')
LIST = re.compile(r'列表|清单|下拉框?|\blist\b|\bdropdown\b', re.I)
SELECTION = re.compile(r'选中|当前[^，,。；;\n]{0,16}(?:为|是|选择)|\bselected\b', re.I)
NO_SELECTION = re.compile(r'删除|不存在|没有|未选中|未选择|不包含|不在|未出现|\b(?:not|no)\b', re.I)


def is_selection(line):
    # "当前用户为管理员" and "当前订单状态为已付款" describe states, not list selections.
    if NO_SELECTION.search(line):
        return False
    if LIST.search(line):
        return bool(SELECTION.search(line))
    return bool(re.search(r'选中|当前(?:工件库|库|记录|项|选项|选择)(?:名)?(?:为|是|选择)|\bselected\b', line, re.I))


def _intent_prompt(case, goal, scope):
    # Don't include future step instructions, test data or the expected assertion.
    purpose = {name: case[key] for key, name in (
        ('module', '模块'), ('test_item', '测试项'), ('title', '标题')
    ) if case.get(key)}
    config = case['policy']['preparation']
    sensor = config.get('sensor') or {}
    if 'skill_scope' in config:
        ip = config['skill_scope'].get('ip')
        scope += ('仅在应用 Skill 明确授权的范围内操作。若操作本身是待测步骤，只核对状态。'
                  '目标无法确认时停止并说明原因。')
        if ip:
            scope += f'仅允许唯一匹配 IP {ip} 的授权目标。'
    if sensor.get('scope') == 'preconditions':
        scope += '仅当本条确实要求传感器处于连接状态时，' + connection_scope(sensor)
    context = json.dumps(purpose, ensure_ascii=False, separators=(',', ':'))
    return (
        f'用例背景（用于理解目标，勿提前执行正式步骤）{context}。结合当前画面和已加载的 Skill 判断本项意图。'
        f'{goal}已满足时不操作。区分所需状态和待测操作，控件名称不代表点击要求。'
        f'{scope}保留已满足的条件，不提前执行正式步骤。遵守已发布 Skill 的禁止操作。'
    )


def preparation_for(case, line):
    """Return the bounded action and optional cleanup around the original assertion."""
    config = case['policy'].get('preparation')
    if not config:
        return None, None
    goal = f'准备前置条件「{line}」。'
    sensor = config.get('sensor') or {}
    if sensor.get('condition') == line:
        return _intent_prompt(case, goal, connection_scope(sensor)), None
    if 'skill_scope' not in config and sensor.get('scope') != 'preconditions' and needs_initial_connection(line):
        # A missing connection grant must not suppress an independent goal on the same line.
        other = [part.strip() for part in re.split(r'[，,；;。]', line)
                 if part.strip() and not re.search(r'传感器|连接|连上|接通|搜索|\bsensor\b', part, re.I)]
        if not other:
            return None, None
        line = '，'.join(other)
        goal = f'准备前置条件中的「{line}」。传感器首次连接状态留给断言核对。'

    mode = config.get('list_mode', 'off')
    selection = is_selection(line)
    listing = LIST.search(line)
    if selection and mode != 'select':
        return None, None
    if mode == 'select' and (listing or selection):
        scope = ('根据前置条件决定是否操作列表。同名时结合用例、测试数据和记录详情判断，'
                 '需要的记录缺失时可按前置条件创建。')
        return _intent_prompt(case, goal, scope), None
    if listing:
        if mode != 'read':
            return None, None
        # Ask for the list, never for an absence that the agent might try to create.
        label = NUMBER.sub('', line[:listing.end()]).rsplit('在', 1)[-1]
        if NO_SELECTION.search(label) or re.search(r'[“「"]', label):
            label = listing.group()
        scope = '已展开则保持，否则展开并等待加载完成。内容由下一条断言核验。不要选择或修改记录。'
        cleanup = None if re.search(r'保持展开|已展开|展开状态', line) else (
            '仅收起为核验展开的下拉列表，保持当前选项不变。若非下拉列表或已收起则不操作。'
        )
        return _intent_prompt(case, f'只读展示{label}。', scope), cleanup
    return _intent_prompt(case, goal, '结合本条用例的测试数据完成所需操作。'), None

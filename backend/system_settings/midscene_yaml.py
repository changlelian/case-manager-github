"""Compile reviewed snapshots into Midscene Test documents.

The server generates data only. Arbitrary uploaded scripts, executable YAML
extensions and model-generated node types are not part of this contract.
"""
import hashlib
import json
import re

import yaml


class ScriptDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _string(dumper, value):
    # Preserve leading zeros, whitespace, and literal environment references.
    if '${' in value or re.fullmatch(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?', value):
        style = '"'
    else:
        style = '|' if '\n' in value and not value.endswith(' ') else None
    return dumper.represent_scalar('tag:yaml.org,2002:str', value, style=style)


ScriptDumper.add_representer(str, _string)
NUMBER = re.compile(r'^(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*')
LABEL = r'[“「"]([^“”「」"\n]{1,80})[”」"]'
TAP = re.compile(r'(?:点击|单击|选择)(?:左侧|右侧|(?:编辑|当前|新建)?(?:窗口|对话框|弹窗)(?:内|中)?)?的?'
                 + LABEL + r'(?:按钮|菜单项)?')
INPUT = re.compile(r'(?:向|在)?' + LABEL + r'(?:输入框|文本框)?(?:中|里)?(?:填写|填入|输入)[“「"]([^“”「」"\n]+)[”」"]')


def _fields(data):
    try:
        obj = json.loads(data)
    except (ValueError, TypeError):
        obj = None
    if isinstance(obj, dict):
        return {k: v for k, v in obj.items() if isinstance(v, str)}
    fields = {}
    for line in (data or '').splitlines():
        pair = re.fullmatch(r'([^：:\t　]{1,64})[：:\t　](.*)', line)
        if pair:
            name, value = pair.groups()
            fields[name] = value if name not in fields else None
    return fields


def _field_input(fields, name, length=None):
    # A short field name must resolve to exactly one literal data entry.
    keys = [name] if name in fields else [k for k in fields if len(name) > 1 and (k.startswith(name) or k.endswith(name))]
    if len(keys) != 1:
        return
    key = keys[0]
    value = fields[key]
    if (not value or value != value.strip() or len(value) > 4096 or
            re.search(r'^(?:留空|为空|空白|不填|不输入|随机|重复)|空格|换行|制表符|个字符|\$\{', value) or
            (length and len(value) != int(length))):
        return
    return {'aiInput': key, 'value': value}


def _clause(text, fields):
    if match := TAP.fullmatch(text):
        return [{'aiTap': match[1]}]
    if match := INPUT.fullmatch(text):
        value = match[2]
        if token := re.fullmatch(r'\$\{([^{}]+)}', value):
            value = fields.get(token[1])
        if value and value.strip() and len(value) <= 4096:
            return [{'aiInput': match[1], 'value': value}]
    if match := re.fullmatch(r'(?:填好|先填|填入|填写)([\w、]{1,128})', text):
        names = re.split('[和、及]', match[1])
        if all(names) and len(names) == len(set(names)):
            return [_field_input(fields, name) for name in names]
    if match := re.fullmatch(r'在(\w{1,32}?)(?:输入框|框)(?:中)?(?:一次)?(?:粘贴|输入)(?:全部)?\s*(\d{1,4})\s*个字符', text):
        return [_field_input(fields, match[1], match[2])]
    if match := re.fullmatch(r'(?:等待|等到)(.{1,150})', text):
        if not re.search(r'\d+\s*(?:毫秒|秒|分钟)|然后|再|并|如果|点击|输入', text):
            return [{'aiWaitFor': match[1]}]


def compile_flow(action, fields, expected):
    """Never persist a partial prefix when the rest needs the planner."""
    text = NUMBER.sub('', action.strip()).rstrip('。；;')
    pair = re.fullmatch('在' + LABEL + '中(?:选择|点击)' + LABEL, text)
    if pair:
        return [{'aiTap': label} for label in pair.groups()]
    parts = re.split(r'[，,；;]\s*', text)
    flow = []
    for index, part in enumerate(parts):
        nodes = _clause(part, fields)
        # A trailing observation is fulfilled by the same step's assertion.
        if not nodes and flow and expected and index == len(parts) - 1:
            observation = re.fullmatch(r'再?(?:查看|观察|核对)(\w{1,40})', part)
            if observation and (observation[1] in expected or (
                    observation[1].endswith('末尾') and re.search(r'末尾|末位', expected))):
                continue
        if not nodes or not all(nodes) or len(flow) + len(nodes) > 48:
            return [{'aiAct': action}]
        flow.extend(nodes)
    return flow


def _legacy_yaml(case, *, android=False):
    script = {'android' if android else 'computer': {}}
    data = case.get('test_data') or ''
    if data:
        script['agent'] = {'aiContexts': {'default': '测试数据：' + data}}
    tasks = script['tasks'] = []
    if (case.get('preconditions') or '').strip():
        tasks.append({'name': '前置条件', 'flow': [{'aiAssert': case['preconditions']}]})
    fields = _fields(data)
    actions = case['actions']
    per_step = case['policy']['verification'] == 'step'
    for i, action in enumerate(actions):
        expected = case['assertions'][i] if per_step else case['expected'] if i == len(actions) - 1 else ''
        flow = compile_flow(action, fields, expected)
        if expected:
            flow.append({'aiAssert': expected})
        tasks.append({'name': f'步骤 {i + 1} · {action}', 'flow': flow})
    # Midscene substitutes env vars before parsing YAML. Escape $ only inside
    # double quoted scalars so imported data survives as literal text.
    return yaml.dump(script, Dumper=ScriptDumper, sort_keys=False, allow_unicode=True, width=10**7).replace('${', r'\x24{')


NATIVE_FORMAT = 'midscene-test/v1'


def _before_each(case):
    """One document per case. Preparation is bounded by the published permissions."""
    policy = case['policy']
    config = policy.get('preparation') or {}
    result = [{'aiAssert': text} for text in policy.get('ready_condition', [])]
    conditions = re.split(r'\r\n?|\n|<br\s*/?>', case.get('preconditions') or '', flags=re.I)
    sensor = config.get('sensor') or {}
    for line in map(str.strip, conditions):
        if not line:
            continue
        # The case supplies the goal. Midscene plans from the live UI and Skill.
        # Preserve each original assertion and the order of the case.
        listing = re.search(r'列表|清单|下拉框?|list\b|dropdown\b', line, re.I)
        reveal = listing and config.get('list_mode') in ('read', 'select')
        selecting = (re.search(r'选中|当前.{0,16}(?:为|是)', line)
                     and not re.search(r'删除|不存在|没有|未选中', line))
        goal = f'根据当前画面和已加载的 Skill 准备前置条件「{line}」。已满足时不操作，达到目标即停止。'
        restrict_device = re.search(r'传感器|激光|连接|断开|重启|关机|硬件', line)
        if sensor.get('condition') == line and sensor.get('mode') == 'skill':
            target = (f"只允许选择唯一匹配 IP {sensor['ip']} 的已授权测试设备。" if sensor.get('ip')
                      else '仅发现一台且能确认是已授权测试设备时才允许连接。发现多台时停止并提示指定目标 IP。')
            result.append({'aiAct': goal + '按应用 Skill 检查传感器连接。已连接目标则直接复用，'
                           '仅在确认断开时搜索。' + target + '核对已选设备后最多连接一次，等待连接状态稳定。'
                           '目标不明或不符时停止并说明原因，不切换、不重连、不操作激光。'})
        elif sensor.get('condition') == line:
            result.append({'aiAct': goal + f"只在断开且能唯一确认目标时连接传感器 {sensor['ip']}。"
                           '复用已连接的目标，不重连、不切换、不操作激光。等待连接状态稳定。'})
        elif config and not restrict_device:
            if selecting and config.get('list_mode') == 'select':
                result.append({'aiAct': goal + '只选择指定的唯一已有记录，不新建、不修改。'})
            elif reveal:
                # Only request the UI state. Passing a negative assertion as the
                # action goal makes the agent fail before the assertion can run.
                label = NUMBER.sub('', line[:listing.end()]).rsplit('在', 1)[-1]
                if re.search(r'没有|不存在|不包含|未出现|不在|[“「"]', label):
                    label = listing.group()
                result.append({'aiAct': f'根据已加载的 Skill 只读展示「{case["module"]}」模块的{label}。'
                              '已展开则保持，否则展开并等待加载完成。只要列表可供查看即完成本步，'
                              '内容由下一条断言核验。不要选择或修改记录。'})
            elif not listing and not selecting:
                result.append({'aiAct': goal + '仅做必要的应用内导航，保留已满足的条件。无法安全完成时停止并说明原因。'})
        result.append({'aiAssert': line})
        if reveal and not restrict_device and not selecting and not re.search(r'保持展开|已展开|展开状态', line):
            result.append({'aiAct': '仅收起为核验展开的下拉列表，保持当前选项不变。若非下拉列表或已收起则不操作。'})
    return result


def _test_nodes(action, fields, expected):
    text = NUMBER.sub('', action.strip()).rstrip('。；;')
    # Preserve each key press when the case explicitly tests whitespace entry.
    match = re.fullmatch(r'在(\w+?)框输入\s*([^\s，,]+)[，,]按(两|二|[1-9])次空格键[，,]再输入' + LABEL, text)
    if match:
        name, first, count, last = match.groups()
        spaces = 2 if count in ('两', '二') else int(count)
        field = _field_input(fields, name)
        if field and field['value'] == first + ' ' * spaces + last:
            prompt = field['aiInput']
            return [
                {'aiInput': {'prompt': prompt, 'value': first, 'options': {'autoDismissKeyboard': False}}},
                *[{'aiKeyboardPress': 'Space'} for _ in range(spaces)],
                {'aiInput': {'prompt': prompt, 'value': last, 'options': {'mode': 'typeOnly'}}},
            ]
    text = re.sub(r'^(按测试数据)?(填写|填好)([\w、]+?)标签下方的可编辑输入框(?=$|[，,])', r'\2\3', text)
    text = re.sub(r'^按测试数据填写(?=[\w、]+$)', '填写', text)
    menu = re.fullmatch(r'点击' + LABEL + r'下拉框中选择' + LABEL + r'(?:，核对(\w+))?', text)
    if menu and (not menu[3] or (expected and menu[3] in expected)):
        return [{'aiTap': menu[1]}, {'aiTap': menu[2]}]
    nodes = compile_flow(text, fields, expected)
    if 'aiAct' in nodes[0]:
        return [{'aiAct': action}]
    return [{'aiInput': {'prompt': n['aiInput'], 'value': n['value']}} if 'aiInput' in n else n for n in nodes]


def _literal_inputs(value):
    # Midscene Test resolves variables AFTER parsing YAML. Only the platform's
    # literal dollar variable is supplied, so test data cannot read host values.
    if isinstance(value, dict):
        return {k: _literal_inputs(v) for k, v in value.items()}
    if isinstance(value, str):
        return value.replace('$' + '{', '$' + '{CM_DOLLAR}{')
    return value


def _document(case):
    fields = _fields(case.get('test_data'))
    actions = case['actions']
    per_step = case['policy']['verification'] == 'step'
    before = _before_each(case)
    steps, sizes = [], []
    for i, action in enumerate(actions):
        expected = case['assertions'][i] if per_step else case['expected'] if i == len(actions) - 1 else ''
        nodes = _test_nodes(action, fields, expected)
        if expected:
            nodes.append({'aiAssert': expected})
        sizes.append(len(nodes))
        steps.extend(nodes)
    steps.extend({'aiAssert': text} for text in case['policy'].get('completion_condition', []))
    doc = {'beforeEach': [_literal_inputs(s) for s in before]} if before else {}
    doc['cases'] = [{'name': f"#{case['id']} · {case['title']}", 'steps': [_literal_inputs(s) for s in steps]}]
    script = yaml.dump(doc, Dumper=ScriptDumper, sort_keys=False, allow_unicode=True, width=10**7)
    return script.replace('$' + '{', r'\x24{'), sizes


def build_yaml(case):
    return _document(case)[0]


def freeze_yaml(case, *, android=False, native=True):
    if case.get('midscene_yaml') and (not native or case.get('yaml_format') == NATIVE_FORMAT):
        return case
    if native:
        script, sizes = _document(case)
        case = dict(case, yaml_format=NATIVE_FORMAT, yaml_step_sizes=sizes)
    else:
        script = _legacy_yaml(case, android=android)
    policy = dict(case['policy'])
    if (case.get('preconditions') or '').strip():
        policy['check_preconditions'] = True
    return dict(case, policy=policy, midscene_yaml=script,
                yaml_sha256=hashlib.sha256(script.encode()).hexdigest())


def supports_yaml(node, *, native=False):
    version = re.fullmatch(r'automation-runner/(\d+)\.(\d+)(?:\.\d+)?/midscene-(?:desktop|android)', node.agent_version)
    return bool(version and tuple(map(int, version.groups())) >= (1, 25 if native else 24))

"""Shared, read-only skill matching for the editor preview and task snapshots."""
import ipaddress
import json
import re

from django.db.models import Q
from rest_framework import serializers

from .models import ApplicationSkill, SystemSetting
from .sensor_intent import check_only_reason, connection_goal, needs_initial_connection


PREPARATION_KEY = 'automation.preconditions'
DEFAULT_PREPARATION = {
    'enabled': True, 'max_actions': 10, 'timeout_seconds': 600, 'list_mode': 'select',
}


class PlatformPreparationSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    max_actions = serializers.IntegerField(min_value=1, max_value=10)
    timeout_seconds = serializers.IntegerField(min_value=10, max_value=600)
    list_mode = serializers.ChoiceField(choices=('off', 'read', 'select'), default='select')
    # Accept the retired field from stored settings and old clients without applying it.
    allow_test_data = serializers.BooleanField(required=False)

    def validate(self, attrs):
        attrs.pop('allow_test_data', None)
        return attrs

    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - self.fields.keys():
            raise serializers.ValidationError({'detail': '仅支持设置自动准备开关、次数、时限和列表权限。'})
        return super().to_internal_value(data)


def platform_preparation():
    value = SystemSetting.objects.filter(key=PREPARATION_KEY).values_list('value', flat=True).first()
    if value is None:
        return DEFAULT_PREPARATION.copy()
    try:
        settings = PlatformPreparationSerializer(data=json.loads(value))
    except ValueError as exc:
        raise serializers.ValidationError('平台前置条件设置无效，请管理员重新保存。') from exc
    settings.is_valid(raise_exception=True)
    return settings.validated_data


def _legacy_sensor_preparation(snapshot, targets):
    """Only legacy Windows workflows bind TCP verification to one assertion."""
    if snapshot['policy'].get('sensor_setup'):
        return {}
    pre = snapshot['preconditions']
    candidates = [s for s in lines(pre) if needs_initial_connection(s)]
    if not candidates:
        return {}
    if not targets:
        return {'sensor_check_reason': '匹配的已发布应用概览未授权自动连接'}
    if len(candidates) != 1 or len(targets) != 1:
        return {'sensor_check_reason': '无法确定唯一的传感器连接条件或目标 IP'}
    goal = candidates[0]
    if reason := check_only_reason(snapshot, goal):
        return {'sensor_check_reason': reason}
    if not connection_goal(goal, legacy=True):
        return {'sensor_check_reason': '前置条件没有明确要求目标传感器处于已连接状态'}
    _, ip = targets.pop()
    try:
        ipaddress.IPv4Address(ip)
    except ValueError:
        return {'sensor_check_reason': '目标 IP 格式无效'}
    forbidden = '\n'.join(snapshot['policy'].get('forbidden_actions', []))
    if re.search(r'搜索传感器|连接|切换设备|断开|掉线|重连|通讯测试|操作设备', forbidden):
        return {'sensor_check_reason': '已发布的 Skill 禁止相关设备操作'}
    addresses = re.findall(r'(?:\d{1,3}\.){3}\d{1,3}', pre + '\n' + (snapshot.get('test_data') or ''))
    if any(address != ip for address in addresses):
        return {'sensor_check_reason': '用例与应用概览的目标 IP 不一致'}
    return {'sensor': {'ip': ip, 'condition': goal}}


def _overview_preparation(snapshot, issues):
    # Existing published grants work without editing revisions or frozen tasks.
    targets = set()
    for skill in snapshot.get('skills', []):
        if skill['kind'] != 'overview':
            continue
        rules = skill.get('rules') or {}
        ip = rules.get('reuse_sensor_ip') or ''
        mode = rules.get('preparation_mode') or ('skill' if rules.get('prepare_sensor') else 'legacy' if ip else '')
        if mode:
            targets.add((mode, ip))
    if all(mode == 'legacy' for mode, _ in targets):
        return _legacy_sensor_preparation(snapshot, targets)
    if len(targets) != 1:
        issues.append('应用概览 Skill 的前置准备方式或目标 IP 不一致，请统一后再执行')
        return None
    mode, ip = targets.pop()
    if mode == 'check':
        return None
    scope = {}
    if ip:
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            issues.append('目标 IP 格式无效')
            return None
        declarations = [line for line in lines(snapshot['preconditions'] + '\n' + (snapshot.get('test_data') or ''))
                        if re.search(r'传感器|目标|设备|工控机|^\s*(?:IP\b|\d+\.)', line, re.I)]
        text = re.sub(r'(?:版本|version|v)\s*[:：]?\s*\d+(?:\.\d+){3}', '', '\n'.join(declarations), flags=re.I)
        if any(address != ip for address in re.findall(r'(?:\d{1,3}\.){3}\d{1,3}', text)):
            issues.append('用例中有未匹配的 IP，请核对前置条件、测试数据与应用概览 Skill 的目标 IP')
            return None
        scope['ip'] = ip
    return {'skill_scope': scope}


def apply_preparation(snapshot, settings, *, for_plan=False, issues=None):
    """Freeze the platform budget once per task. Only the case supplies the target state."""
    if not settings['enabled'] or not lines(snapshot.get('preconditions') or ''):
        return
    policy = snapshot['policy']
    scope = _overview_preparation(snapshot, issues if issues is not None else [])
    policy['check_preconditions'] = True
    if scope is None:
        policy.pop('preparation', None)
        return
    policy['preparation'] = {
        **scope,
        'mode': 'goal', 'planner': 'midscene', 'list_mode': settings.get('list_mode', 'off'),
        'max_actions': settings['max_actions'], 'timeout_seconds': settings['timeout_seconds'],
    }
    if not for_plan and policy['verification'] == 'auto':
        policy['verification'] = 'final'


class SkillRulesSerializer(serializers.Serializer):
    failure_recovery = serializers.ChoiceField(choices=['inherit', 'preserve', 'cancel_empty'], required=False)
    preparation_mode = serializers.ChoiceField(choices=['skill', 'check'], required=False)
    prepare_sensor = serializers.BooleanField(required=False)
    reuse_sensor_ip = serializers.IPAddressField(protocol='ipv4', required=False, allow_blank=True)
    require_data = serializers.BooleanField(required=False)
    require_device = serializers.BooleanField(required=False)
    check_preconditions = serializers.BooleanField(required=False)
    ready_condition = serializers.CharField(max_length=800, required=False, allow_blank=True)
    forbidden_actions = serializers.CharField(max_length=800, required=False, allow_blank=True)
    completion_condition = serializers.CharField(max_length=800, required=False, allow_blank=True)
    verification = serializers.ChoiceField(choices=['auto', 'final', 'step'], required=False)

    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - self.fields.keys():
            raise serializers.ValidationError('包含不支持的执行约束。')
        return super().to_internal_value(data)


def published_skills(project, version):
    # The draft may already point to another library, version or module.
    result = []
    scope = Q(project=project) | Q(kind=ApplicationSkill.Kind.PLATFORM)
    for skill in ApplicationSkill.objects.filter(scope).only('id', 'revisions').order_by('id'):
        if not skill.revisions:
            continue
        revision = skill.revisions[-1]
        if (revision.get('library') in (None, '', version.category)
                and revision.get('software_version') in ('', version.name)):
            result.append(dict(revision, id=skill.pk))
    return result


def lines(value):
    return [s.strip() for s in re.split(r'\r\n?|\n|<br\s*/?>', value, flags=re.I) if s.strip()]


def matching_skills(module, published):
    platform = [s for s in published if s['kind'] == 'platform']
    overview = [s for s in published if s['kind'] == 'overview']
    modules = [s for s in published if s['kind'] == 'module' and s['module'] == module]
    return platform + overview + modules


def requirement_issue(skills, field, message):
    owners = '、'.join(f"{s['name']} · R{s['number']}" for s in skills if s.get('rules', {}).get(field))
    return f'{message}（{owners}）' if owners else message


def sensor_setup(case, actions, skills, issues):
    """Only a leading, dedicated preparation block can be replaced by a state check."""
    targets = {s['rules']['reuse_sensor_ip'] for s in skills
               if s['kind'] == 'overview' and s.get('rules', {}).get('reuse_sensor_ip')
               and not s['rules'].get('prepare_sensor') and not s['rules'].get('preparation_mode')}
    if not targets or not actions:
        return
    intent = '\n'.join((case.module, case.title, getattr(case, 'test_item', '') or ''))
    if re.search(r'搜索|连接|断开|重连|掉线|断线|切换设备|通讯测试', intent):
        return
    if re.search(r'必须执行|强制连接|重新连接|重连|断开|切换传感器|切换设备|断线|掉线|必须(?:搜索|连接)',
                 '\n'.join([case.preconditions, case.test_data, *actions, case.expected])):
        return
    # A dialog, device-list or connection-action assertion is a test in its own right.
    if re.search(r'搜索传感器.{0,8}(?:页|弹窗|对话框|窗口)|传感器列表|传感器卡片|连接传感器|连接成功提示',
                 case.expected):
        return
    clean = [re.sub(r'^(?:第?\d+[.、．)）步]|[（(]\d+[)）])\s*', '', a.strip()).rstrip('。')
             for a in actions]
    launch = r'(?:启动|打开)(?:新版本)?(?:激光跟踪|激光焊缝跟踪)?(?:软件|客户端)'
    start = 0
    if re.fullmatch(launch + r'(?:，等待[^，。；]+加载完成)?', clean[0]):
        start = 1
    if start >= len(clean):
        return
    end = start
    if re.fullmatch(r'(?:点击|打开)?[「“"]?搜索传感器[」”"]?(?:按钮)?(?:[、，,]等待搜索传感器(?:页面|弹窗|对话框)弹出)?',
                    clean[start]):
        end += 1
    selection = r'(?:在传感器列表中)?(?:点击|选择)(?:被测|目标)?传感器(?:卡片)?'
    if end < len(clean) and re.fullmatch(selection, clean[end]):
        end += 1
    if end >= len(clean) or not re.fullmatch(
            rf'(?:{selection}[，、,])?(?:点击[「“"]?连接传感器[」”"]?(?:按钮)?|'
            rf'(?:{launch}并)?连接(?:支持\s*JOB\s*读写的)?(?:目标|被测|真实)?传感器)', clean[end]):
        return
    # Never turn an entire case into a skip, even if its title was ambiguous.
    if end == len(clean) - 1:
        return
    if len(targets) != 1:
        issues.append('应用概览中的传感器目标 IP 不一致，请核对后再执行')
        return
    ip = targets.pop()
    declared = re.findall(r'(?:\d{1,3}\.){3}\d{1,3}', '\n'.join([case.preconditions, case.test_data, *actions[:end + 1]]))
    if any(address != ip for address in declared):
        issues.append('用例准备步骤或测试数据中的 IP 与应用概览的传感器 IP 不一致，请核对目标')
        return
    return {'ip': ip, 'first': start + 1, 'last': end + 1}


def prepare_case(case, published, *, for_plan=False):
    skills = matching_skills(case.module, published)
    rules = [s.get('rules', {}) for s in skills]
    modes = {r['verification'] for r in rules if r.get('verification') in ('step', 'final')}
    checks = {key: [r[key] for r in rules if r.get(key)]
              for key in ('ready_condition', 'forbidden_actions', 'completion_condition')}
    check_preconditions = any(r.get('check_preconditions') for r in rules)
    steps, expected = lines(case.steps), lines(case.expected)
    issues = []
    setup = sensor_setup(case, steps, skills, issues)
    recovery = {r.get('failure_recovery') for r in rules} & {'preserve', 'cancel_empty'}
    desktop = bool(modes or check_preconditions or any(checks.values()) or setup or recovery)
    # Interface checks require Midscene, but only an explicit skill setting
    # constrains which verification mode a reviewer may choose.
    verification = 'step' if 'step' in modes else 'final' if 'final' in modes else 'auto'
    if desktop and not for_plan and verification == 'auto':
        verification = 'final'
    policy = {
        **checks, 'verification': verification,
        'check_preconditions': check_preconditions,
        'require_device': any(r.get('require_device') for r in rules),
        'require_data': any(r.get('require_data') for r in rules),
    }
    if recovery:
        # A restriction in any published layer overrides a grant in another.
        policy['failure_recovery'] = 'preserve' if 'preserve' in recovery else 'cancel_empty'
    if setup:
        policy['sensor_setup'] = setup
    if not steps or not expected:
        issues.append('缺少测试步骤或预期结果')
    if not any(skill['kind'] == 'module' for skill in skills):
        issues.append('缺少匹配的已发布模块skill')
    if policy['require_data'] and not case.test_data.strip():
        issues.append(requirement_issue(skills, 'require_data', '技能要求填写测试数据'))
    if check_preconditions and not case.preconditions.strip():
        issues.append(requirement_issue(skills, 'check_preconditions', '技能要求核对前置条件，请先在用例中填写前置条件'))
    if len(modes) > 1:
        issues.append('已发布技能的验证方式冲突，请统一为逐步验证或最终验证')
    if desktop and len(steps) > 12:
        issues.append('Midscene 每条用例最多支持 12 个步骤')
    if verification == 'step' and len(steps) != len(expected):
        issues.append(f'逐步验证需要步骤和预期逐行对应，当前有 {len(steps)} 个步骤、{len(expected)} 条预期')
    return {
        'id': case.pk, 'title': case.title, 'module': case.module, 'test_item': getattr(case, 'test_item', ''),
        'preconditions': case.preconditions, 'steps': case.steps, 'test_data': case.test_data,
        'expected': case.expected, 'skills': skills, 'policy': policy,
        'actions': steps, 'assertions': expected if verification == 'step' else [],
    }, issues

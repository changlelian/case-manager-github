"""Resolve a worker's references against the task snapshot, never the current skill draft."""
from rest_framework import serializers


class RuleIssueInput(serializers.Serializer):
    field = serializers.ChoiceField(choices=('ready_condition', 'preconditions', 'forbidden_actions', 'completion_condition'))
    index = serializers.IntegerField(min_value=0)
    status = serializers.ChoiceField(choices=('violation', 'uncertain'))
    quote = serializers.CharField(max_length=800, allow_blank=True, default='')
    reason = serializers.CharField(max_length=500)
    step_number = serializers.IntegerField(min_value=1, required=False, allow_null=True)


def rule_sources(case, field):
    policy = case.get('policy', {})
    skills = case.get('skills', [])
    if field == 'preconditions':
        if not policy.get('check_preconditions') or not case.get('preconditions'):
            return []
        source = next((s for s in skills if s.get('rules', {}).get('check_preconditions')), None)
        return [(case['preconditions'], source)]
    sources = [s for s in skills if s.get('rules', {}).get(field)]
    return [
        (text, sources[i] if i < len(sources) and sources[i]['rules'][field] == text else None)
        for i, text in enumerate(policy.get(field, []))
    ]


def resolve_issues(case, issues):
    result = []
    for issue in issues:
        field, index = issue['field'], issue['index']
        sources = rule_sources(case, field)
        if index >= len(sources):
            raise serializers.ValidationError({'rule_issues': '规则不属于该用例的执行快照。'})
        text, skill = sources[index]
        quote = issue.get('quote', '')
        if quote and quote not in text:
            raise serializers.ValidationError({'rule_issues': '引用内容与规则原文不一致。'})
        number = issue.get('step_number')
        actions = case.get('actions', [])
        if number and number > len(actions):
            raise serializers.ValidationError({'rule_issues': '关联步骤不存在。'})
        result.append({
            **issue, 'rule': text, 'action': actions[number - 1] if number else '',
            'skill': {key: skill[key] for key in ('id', 'name', 'kind', 'number')} if skill else None,
        })
    return result


def legacy_issues(case, event):
    # Older agents saved one boolean for the whole gate. Do not infer a violation.
    if event['actual'] == '无法确认用例符合技能的禁止操作限制，未操作软件。':
        fields = ('forbidden_actions',)
    elif event['actual'].startswith('技能执行前检查未通过，未操作软件。'):
        fields = ('ready_condition', 'preconditions')
    elif event['step'] == '技能结束检查' and event['outcome'] == 'failed':
        fields = ('completion_condition',)
    else:
        return []
    return resolve_issues(case, [
        {'field': field, 'index': i, 'status': 'legacy', 'reason': '旧版执行器只保存了整体检查结果，无法确定触发拦截的具体条款。'}
        for field in fields for i in range(len(rule_sources(case, field)))
    ])

"""Discoveries are scoped to the running application. Only successful formal
steps can promote a discovered selector to a replayable target."""
from hashlib import sha256
import json

from rest_framework import serializers

from .automation_elements import ControlSelector
from .models import AutomationElement, AutomationPage


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()).hexdigest()


def application_key(path):
    return sha256(path.strip().lower().encode()).hexdigest()


def control_key(page_key, selector):
    return digest([page_key, selector['role'], selector.get('id') or selector['label'], selector.get('parent', '')])


def context_key(case):
    return digest([[(s['id'], s['number']) for s in case.get('skills', [])], case.get('policy')])


def scope(task, module, app):
    path = (task.windows_launch or {}).get('path')
    if not task.version_id or not task.node_id or task.android_target or (path and app != application_key(path)):
        raise serializers.ValidationError({'page_map': '页面信息与当前应用不符。'})
    return dict(project_id=task.project_id, version_id=task.version_id, node_id=task.node_id, module=module, app=app)


def page_catalog(task, case, app):
    pages = AutomationPage.objects.filter(**scope(task, case['module'], app))
    context = context_key(case)
    results = []
    for item in AutomationElement.objects.filter(page__in=pages).select_related('page'):
        ready = (item.enabled and item.status == item.page.status == 'verified' and
                 item.context == context and not item.locator.get('observe'))
        control = item.locator.get('control')
        results.append(dict(id=item.pk, key=item.key, name=item.name, kind=item.kind, enabled=item.enabled,
                            page=item.page.key, page_name=item.page.name, status=item.page.status,
                            signature=control_key('', control) if control else None, locator=item.locator if ready else {}))
    return results


class TransitionProof(serializers.Serializer):
    kind = serializers.ChoiceField(choices=['tap', 'input'])
    state = ControlSelector(required=False)


class PageControl(serializers.Serializer):
    name = serializers.RegexField(r'^[\w一-鿿 ·（）()-]{1,80}$')
    control = ControlSelector()
    id = serializers.IntegerField(min_value=1, required=False)
    operations = serializers.ListField(child=serializers.ChoiceField(choices=AutomationElement.KINDS), max_length=10)
    position = serializers.IntegerField(min_value=1, max_value=96, required=False)
    conflict = serializers.BooleanField(default=False)
    proof = TransitionProof(required=False)
    outcome = serializers.ChoiceField(choices=['reuse', 'miss', 'invalid'], required=False)

    def validate(self, attrs):
        proof = attrs.get('proof')
        if attrs.get('outcome') and not attrs.get('id'):
            raise serializers.ValidationError('复用反馈缺少来源。')
        if proof:
            kind = proof['kind']
            role = attrs['control']['role']
            if (kind not in attrs['operations'] or not attrs.get('position') or
                    (kind == 'input' and (role != 'Edit' or proof.get('state'))) or
                    (kind == 'tap' and (not proof.get('state') or role not in (
                        'Button', 'MenuItem', 'TabItem', 'ListItem', 'TreeItem', 'Hyperlink', 'SplitButton')))):
                raise serializers.ValidationError('控件与验证动作不匹配。')
        return attrs


class Entrance(serializers.Serializer):
    parent = serializers.RegexField(r'^[a-f0-9]{64}$')
    via = serializers.RegexField(r'^[\w一-鿿 ·（）()-]{1,80}$')


class PageNode(serializers.Serializer):
    key = serializers.RegexField(r'^[a-f0-9]{64}$')
    name = serializers.RegexField(r'^[\w一-鿿 ·（）()-]{1,80}$')
    entries = Entrance(many=True, max_length=96)
    status = serializers.ChoiceField(choices=['pending', 'verified', 'conflict'])
    controls = PageControl(many=True, max_length=512)


class PageMap(serializers.Serializer):
    app = serializers.RegexField(r'^[a-f0-9]{64}$')
    nodes = PageNode(many=True, max_length=96, allow_empty=False)

    def validate_nodes(self, nodes):
        if len({node['key'] for node in nodes}) != len(nodes) or sum(len(n['controls']) for n in nodes) > 4096:
            raise serializers.ValidationError('页面重复或控件过多。')
        return nodes


def connect_page(page, entries, known):
    for entry in entries:
        parent = known.get(entry['parent'])
        if not parent or parent.pk == page.pk:
            continue
        link = dict(parent=parent.pk, via=entry['via'])
        if link not in page.entrances and len(page.entrances) < 64:
            page.entrances.append(link)
        if page.parent_id or page.name == '主界面':
            continue
        seen = {page.pk}
        cursor = parent
        while cursor and cursor.pk not in seen:
            seen.add(cursor.pk)
            cursor = cursor.parent
        if cursor is None:
            page.parent = parent


def update_control(page, item, row, case, step, origin, context):
    formal = origin == 'formal'
    proof = row.get('proof') if formal else None
    outcome = row.get('outcome') if formal else None
    if not item.enabled or (row.get('id') and row['id'] != item.pk):
        return
    old = item.locator.get('control')
    if (old and old != row['control']) or row.get('conflict'):
        if formal:
            item.status = 'conflict'
            if not item.pk:
                item.kind = 'input' if row['control']['role'] == 'Edit' else 'tap'
                item.locator = {'control': row['control'], 'observe': True}
            item.save()
        return
    previous_status = item.status
    if outcome in ('reuse', 'invalid'):
        if item.context != context or item.status != 'verified':
            return
        item.reuses += 1
        if outcome == 'invalid':
            item.status = 'invalid'
            item.locator = {'control': row['control'], 'observe': True}
            item.save(update_fields=['status', 'locator', 'reuses', 'updated_at'])
            return
        item.successes += 1
    elif outcome == 'miss':
        item.misses += 1
    if not formal and item.pk:
        return
    if ' · ' in item.name or not item.pk:
        item.name = row['name']
    if not item.locator:
        item.locator = {'control': row['control'], 'observe': True}
    if origin != 'explore':
        item.operations = list(dict.fromkeys([*item.operations, *row['operations']]))
    if not item.pk:
        item.status = 'new' if origin == 'explore' else 'pending'
        item.kind = 'input' if row['control']['role'] == 'Edit' else 'tap'
    if proof and page.status == 'verified':
        item.kind = proof['kind']
        item.status = 'verified'
        item.context = context
        item.locator = {'control': row['control'], **({'state': proof['state']} if proof.get('state') else {})}
    elif item.status == 'new' and formal:
        item.status = 'pending'
    if case and row.get('position') and (proof or not item.learned_case_id):
        item.learned_case_id = case['id']
        item.learned_step = step
        item.locator['position'] = row['position']
    if not item.pk or row['operations'] or outcome or previous_status != item.status:
        item.save()


def save_pages(task, module, page_map, case=None, step=None, origin='formal'):
    filters = scope(task, module, page_map['app'])
    context = context_key(case) if case else ''
    base = {k: v for k, v in filters.items() if k != 'app'}
    pages = list(AutomationPage.objects.filter(**filters))
    known = {p.key: p for p in pages}
    for node in page_map['nodes']:
        if node['key'] not in known:
            known[node['key']] = AutomationPage.objects.create(**filters, key=node['key'], name=node['name'])
    for node in page_map['nodes']:
        page = known[node['key']]
        if origin == 'formal' or page.status == 'new':
            connect_page(page, node['entries'], known)
            if origin == 'formal':
                if node['name'] != page.name:
                    page.status = 'conflict'
                elif node['status'] == 'pending' and page.status == 'pending' and any(
                        c.get('proof') for c in node['controls']):
                    page.status = 'verified'
                elif node['status'] != 'pending' or page.status != 'verified':
                    page.status = node['status']
            elif origin == 'history' and page.status == 'new':
                page.status = 'pending'
            page.save()
        controls = {c.key: c for c in page.controls.all()}
        for row in node['controls']:
            key = control_key(page.key, row['control'])
            item = controls.get(key)
            if not item:
                if row.get('id'):
                    continue  # Removed while the task was running.
                item = AutomationElement(**base, page=page, key=key, name=row['name'])
                controls[key] = item
            update_control(page, item, row, case, step, origin, context)


def record_page_event(task, case, event, step, page_map):
    exploration = event.get('exploration')
    controls = [c for node in page_map['nodes'] for c in node['controls']]
    if exploration:
        if step or any(c.get('proof') or c.get('outcome') or c.get('operations') for c in controls):
            raise serializers.ValidationError({'page_map': '探索只能发现控件。'})
        module = task.explorations[exploration - 1]['module']
    else:
        if not case or case['id'] != task.current_case_id or event['is_result']:
            raise serializers.ValidationError({'page_map': '只允许回传当前用例的正式步骤。'})
        steps = case.get('actions') or [s.strip() for s in case.get('steps', '').splitlines() if s.strip()]
        if not step or step > len(steps) or event['step'] != f'步骤 {step} · {steps[step-1]}'[:120].rstrip():
            raise serializers.ValidationError({'page_map': '页面反馈与步骤不匹配。'})
        module = case['module']
        invalid = [c for c in controls if c.get('outcome') == 'invalid']
        if invalid:
            if event['outcome'] != 'error' or len(controls) != 1:
                raise serializers.ValidationError({'page_map': '仅定位异常可标记单个控件失效。'})
            filters = scope(task, module, page_map['app'])
            row = invalid[0]
            for node in page_map['nodes']:
                if row not in node['controls']:
                    continue
                item = AutomationElement.objects.filter(pk=row['id'], page__in=AutomationPage.objects.filter(
                    **filters, key=node['key']), key=control_key(node['key'], row['control'])).first()
                if item:
                    update_control(item.page, item, row, case, step, 'formal', context_key(case))
                    if not item.page.controls.filter(status='verified').exists():
                        item.page.status = 'invalid'
                        item.page.save(update_fields=['status', 'updated_at'])
            return
    if event['outcome'] == 'passed' and event.get('screenshot'):
        save_pages(task, module, page_map, case, step, 'explore' if exploration else 'formal')

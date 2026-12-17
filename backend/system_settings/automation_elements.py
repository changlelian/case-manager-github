"""Element library. The active task determines the scope, never a worker-supplied project."""
from django.db.models import Count, F
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsPasswordChangeDone
from .automation_scope import CanRunAutomation, accessible_projects
from .models import AutomationElement, AutomationPage


class ElementSummary(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name')
    version_name = serializers.CharField(source='version.name')
    node_name = serializers.CharField(source='node.name')
    platform = serializers.CharField(source='node.platform')
    ready = serializers.SerializerMethodField()
    method = serializers.SerializerMethodField()
    action_number = serializers.SerializerMethodField()
    observe_only = serializers.SerializerMethodField()
    kind_name = serializers.CharField(source='get_kind_display')
    page_name = serializers.CharField(source='page.name', default='')
    control_type = serializers.SerializerMethodField()
    action_names = serializers.SerializerMethodField()

    def get_control_type(self, item):
        return item.locator.get('control', {}).get('role', '')

    def get_action_names(self, item):
        labels = dict(AutomationElement.KINDS)
        return [labels[k] for k in item.operations if k in labels]

    def get_ready(self, item):
        if item.page_id:
            return item.page.status == item.status == 'verified' and not self.get_observe_only(item)
        return bool(item.locator) and not self.get_observe_only(item)

    def get_observe_only(self, item):
        return bool(item.locator.get('observe'))

    def get_action_number(self, item):
        return item.locator.get('position')

    def get_method(self, item):
        if item.locator.get('control'):
            return 'uia_image' if item.locator.get('patch') else 'uia'
        return 'image' if item.locator.get('patch') else 'none'

    class Meta:
        model = AutomationElement
        read_only_fields = ('id', 'project', 'project_name', 'version', 'version_name', 'module', 'node', 'node_name',
                            'platform', 'name', 'kind', 'kind_name', 'ready', 'learned_case_id', 'learned_step',
                            'method', 'action_number', 'observe_only', 'page', 'page_name', 'status',
                            'control_type', 'action_names',
                            'reuses', 'successes', 'misses', 'updated_at')
        fields = (*read_only_fields, 'enabled')


class AutomationElementViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin,
                               viewsets.GenericViewSet):
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']
    serializer_class = ElementSummary
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, CanRunAutomation]
    filterset_fields = ['project', 'version', 'node', 'enabled', 'kind', 'status']
    search_fields = ['name', 'module', 'node__name', 'version__name', 'page__name']

    def get_queryset(self):
        items = AutomationElement.objects.filter(project__in=accessible_projects(self.request.user)).select_related(
            'project', 'version', 'node', 'page',
        )
        # "page" is already reserved by the REST paginator.
        group = self.request.query_params.get('screen')
        if group == 'legacy':
            return items.filter(page__isnull=True)
        if group == 'mapped':
            return items.filter(page__isnull=False)
        if group:
            if not group.isdecimal() or len(group) > 18:
                raise serializers.ValidationError('页面编号无效。')
            return items.filter(page_id=int(group))
        return items

    @action(detail=False, methods=['get'], url_path='pages')
    def pages(self, request):
        projects = accessible_projects(request.user)
        params = {}
        for field in ('project', 'version', 'node'):
            value = request.query_params.get(field)
            if value:
                if not value.isdecimal() or len(value) > 18:
                    raise serializers.ValidationError('筛选参数无效。')
                params[field + '_id'] = int(value)
        pages = AutomationPage.objects.filter(project__in=projects, **params).select_related(
            'project', 'version', 'node').annotate(total=Count('controls')).order_by('module', 'pk')
        legacy = AutomationElement.objects.filter(project__in=projects, page__isnull=True, **params).count()
        return Response({'legacy': legacy, 'pages': [
            dict(id=p.pk, parent=p.parent_id, name=p.name, module=p.module, project=p.project_id,
                 project_name=p.project.name, version=p.version_id, version_name=p.version.name,
                 node=p.node_id, node_name=p.node.name, status=p.status, count=p.total,
                 entrances=p.entrances) for p in pages]})

    def perform_update(self, serializer):
        # A switch must not overwrite statistics collected by a runner at the same time.
        serializer.instance.enabled = serializer.validated_data['enabled']
        serializer.instance.save(update_fields=['enabled', 'updated_at'])

    def partial_update(self, request, *args, **kwargs):
        if not isinstance(request.data, dict) or set(request.data) != {'enabled'}:
            raise serializers.ValidationError('仅支持修改元素的启用状态。')
        return super().partial_update(request, *args, **kwargs)


class VisualLocator(serializers.Serializer):
    width = serializers.IntegerField(min_value=32, max_value=32768)
    height = serializers.IntegerField(min_value=32, max_value=32768)
    u = serializers.IntegerField(min_value=0, max_value=999999)
    v = serializers.IntegerField(min_value=0, max_value=999999)
    patch = serializers.RegexField(r'^[a-f0-9]{64}$')
    layout = serializers.RegexField(r'^[a-f0-9]{128}$')
    after = serializers.RegexField(r'^[a-f0-9]{128}$')


class ControlSelector(serializers.Serializer):
    role = serializers.ChoiceField(choices=['Button', 'Edit', 'MenuItem', 'TabItem', 'ListItem', 'TreeItem',
                                            'CheckBox', 'RadioButton', 'ComboBox', 'Hyperlink', 'SplitButton', 'Slider'])
    id = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    label = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    parent = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)

    def to_internal_value(self, data):
        attrs = super().to_internal_value(data)
        if set(data) - self.fields.keys() or not (attrs.get('id') or attrs.get('label')):
            raise serializers.ValidationError('缺少控件标识。')
        return attrs


class ElementLocator(serializers.Serializer):
    control = ControlSelector(required=False)
    state = ControlSelector(required=False)
    position = serializers.IntegerField(min_value=1, max_value=96, required=False)
    observe = serializers.BooleanField(required=False)

    def to_internal_value(self, data):
        result = super().to_internal_value(data)
        visual = VisualLocator()
        if set(data) - self.fields.keys() - visual.fields.keys():
            raise serializers.ValidationError('定位信息不能包含额外数据。')
        if visual.fields.keys() & data.keys():
            result.update(visual.run_validation(data))
        if not (result.get('control') or result.get('patch') or result.get('observe')):
            raise serializers.ValidationError('缺少有效的定位信息。')
        return result


class ElementResult(serializers.Serializer):
    key = serializers.RegexField(r'^[a-f0-9]{64}$')
    name = serializers.CharField(max_length=100)
    kind = serializers.ChoiceField(choices=AutomationElement.KINDS)
    source = serializers.ChoiceField(choices=['learn', 'reuse', 'miss', 'invalid', 'observe'])
    locator = ElementLocator(required=False)
    id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, attrs):
        loc = attrs.get('locator', {})
        if attrs['source'] == 'observe':
            if not loc.get('observe') or not loc.get('position') or 'state' in loc:
                raise serializers.ValidationError('动作记录缺少序号或包含复用条件。')
        elif loc.get('observe') or attrs['kind'] not in ('tap', 'input'):
            raise serializers.ValidationError('该动作只支持记录。')
        elif loc.get('control'):
            role = loc['control']['role']
            if attrs['kind'] == 'input':
                if role != 'Edit' or 'state' in loc:
                    raise serializers.ValidationError('输入操作需要可验证的输入框。')
            elif role not in ('Button', 'MenuItem', 'TabItem', 'ListItem', 'TreeItem', 'Hyperlink', 'SplitButton') or not loc.get('state'):
                raise serializers.ValidationError('点击控件需要可验证的后续状态。')
        elif 'state' in loc:
            raise serializers.ValidationError('缺少操作控件。')
        return attrs


def scoped_elements(task, case):
    return AutomationElement.objects.filter(page__isnull=True, project_id=task.project_id, version_id=task.version_id,
                                            node_id=task.node_id, module=case['module'])


def element_candidates(task, case, keys):
    return list(scoped_elements(task, case).filter(key__in=keys).values('id', 'key', 'enabled', 'locator'))


def record_elements(task, case, results, event, step_number):
    """Commit only this step. A later business assertion cannot invalidate a known target."""
    if not task.version_id or not task.node_id:
        return
    passed = event['outcome'] == 'passed'
    if event['is_result']:
        # 1.11 sends a single batch with no step attribution. A failed batch gives
        # no evidence of which (if any) locator failed. Preserve existing entries.
        if step_number is not None or any(row['source'] in ('invalid', 'observe') for row in results):
            raise serializers.ValidationError({'elements': '最终结果不能包含步骤定位反馈。'})
        if not passed:
            return
    else:
        steps = case.get('actions') or [s.strip() for s in case.get('steps', '').splitlines() if s.strip()]
        if (not step_number or step_number > len(steps) or
                event['step'] != f'步骤 {step_number} · {steps[step_number - 1]}'[:120].rstrip()):
            raise serializers.ValidationError({'elements': '元素反馈必须对应当前用例的实际操作步骤。'})
        if any(row['source'] == 'invalid' for row in results) and (event['outcome'] != 'error' or len(results) != 1):
            raise serializers.ValidationError({'elements': '仅定位异常可标记元素失效。'})
        if passed and not event.get('screenshot'):
            return
    provenance = {'learned_case_id': case['id'], 'learned_step': step_number}
    records = scoped_elements(task, case)
    for row in results:
        key = row['key']
        locator = row.get('locator')
        if row['source'] in ('learn', 'observe'):
            if passed and locator:
                item, created = records.get_or_create(
                    project_id=task.project_id, version_id=task.version_id, node_id=task.node_id,
                    module=case['module'], key=key,
                    defaults={'name': row['name'], 'kind': row['kind'], 'locator': locator, **provenance},
                )
                if row['source'] == 'observe' and not created and item.locator.get('observe') and item.enabled:
                    records.filter(pk=item.pk, enabled=True).update(
                        name=row['name'], locator=locator, updated_at=timezone.now(), **provenance)
            continue
        # Don't resurrect an entry deleted or disabled while the case was running.
        target = records.filter(id=row.get('id'), key=key, enabled=True, kind=row['kind'])
        changes = {'updated_at': timezone.now()}
        if row['source'] in ('reuse', 'invalid'):
            changes['reuses'] = F('reuses') + 1
            if row['source'] == 'invalid':
                changes['locator'] = {}
            elif passed:
                changes['successes'] = F('successes') + 1
                if locator and locator.get('control'):
                    changes.update(locator=locator, **provenance)
        else:
            changes['misses'] = F('misses') + 1
            if passed and locator:
                changes.update(locator=locator, **provenance)
        target.update(**changes)

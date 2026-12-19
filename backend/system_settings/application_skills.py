import json

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from accounts.permissions import IsPasswordChangeDone
from projects.models import Version
from testcases.models import TestCase

from .models import ApplicationSkill, SystemSetting
from .skill_rules import (
    PREPARATION_KEY, PlatformPreparationSerializer, SkillRulesSerializer,
    apply_preparation, platform_preparation, prepare_case, published_skills,
)
from .views import IsSystemAdmin


class SkillChanged(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = '技能已被更新，请刷新后重试。'


def validate_case_version(project, library, name):
    if not name:
        raise serializers.ValidationError({'software_version': '请选择用例版本。'})
    versions = project.versions.filter(name=name)
    if library:
        versions = versions.filter(category=library)
    if not versions.exists():
        raise serializers.ValidationError({'software_version': '请选择当前项目和用例库下的有效版本。'})


def update_skill(skill, fields, updated_at=None):
    updated_at = updated_at or timezone.now()
    if not ApplicationSkill.objects.filter(pk=skill.pk, updated_at=skill.updated_at).update(
        **fields, updated_at=updated_at,
    ):
        raise SkillChanged()
    for name, value in fields.items():
        setattr(skill, name, value)
    skill.updated_at = updated_at
    return skill


class ApplicationSkillSerializer(serializers.ModelSerializer):
    rules = SkillRulesSerializer(required=False)

    class Meta:
        model = ApplicationSkill
        fields = ['id', 'project', 'library', 'name', 'kind', 'module', 'software_version', 'body', 'rules',
                  'has_draft', 'revisions', 'updated_at']
        read_only_fields = ['id', 'has_draft', 'revisions', 'updated_at']
        extra_kwargs = {'module': {'trim_whitespace': False}}

    def validate(self, attrs):
        if 'rules' in attrs and self.instance and self.partial:
            attrs['rules'] = {**self.instance.rules, **attrs['rules']}
        # Do not carry an old per-skill control list into an edited draft.
        if 'rules' in attrs:
            attrs['rules'].pop('preparation', None)
        kind = attrs.get('kind', getattr(self.instance, 'kind', None))
        platform = kind == ApplicationSkill.Kind.PLATFORM
        if self.instance and platform != (self.instance.kind == ApplicationSkill.Kind.PLATFORM):
            raise serializers.ValidationError({'kind': '平台规则和项目技能不能互相转换。'})
        if platform:
            if any(attrs.get(key) for key in ('project', 'library', 'software_version', 'module')):
                raise serializers.ValidationError({'kind': '平台规则适用于所有项目，请勿指定项目、用例库、版本或模块。'})
            if any(attrs.get('rules', {}).get(key) for key in ('reuse_sensor_ip', 'prepare_sensor', 'preparation_mode')):
                raise serializers.ValidationError({'rules': '仅应用概览可设置前置准备方式。'})
        else:
            self.validate_project_scope(attrs)
        module = attrs.get('module', getattr(self.instance, 'module', ''))
        if kind == ApplicationSkill.Kind.MODULE:
            if not module.strip():
                raise serializers.ValidationError({'module': '请选择关联模块。'})
        else:
            attrs['module'] = ''
            rules = attrs.get('rules', getattr(self.instance, 'rules', {}))
            attrs['rules'] = {k: v for k, v in rules.items() if k not in ('verification', 'completion_condition')}
        if kind != ApplicationSkill.Kind.OVERVIEW:
            attrs.setdefault('rules', dict(getattr(self.instance, 'rules', {})))
            attrs['rules'].pop('reuse_sensor_ip', None)
            attrs['rules'].pop('prepare_sensor', None)
            attrs['rules'].pop('preparation_mode', None)
        elif attrs['rules'].get('preparation_mode'):
            attrs['rules'].pop('prepare_sensor', None)
            if attrs['rules']['preparation_mode'] == 'check':
                attrs['rules'].pop('reuse_sensor_ip', None)
        elif attrs['rules'].get('prepare_sensor') is False:
            # Explicitly disabling the new grant must not re-enable legacy IP mode on PATCH.
            attrs['rules'].pop('reuse_sensor_ip', None)
        return attrs

    def validate_project_scope(self, attrs):
        project = attrs.get('project', getattr(self.instance, 'project', None))
        if not project:
            raise serializers.ValidationError({'project': '请选择所属项目。'})
        if self.instance and project.pk != self.instance.project_id:
            raise serializers.ValidationError({'project': '已创建的技能不能转移到其他项目。'})
        validate_case_version(
            project,
            attrs.get('library', getattr(self.instance, 'library', '')),
            attrs.get('software_version', getattr(self.instance, 'software_version', '')),
        )

    def update(self, instance, validated_data):
        changes = {name: value for name, value in validated_data.items() if getattr(instance, name) != value}
        return update_skill(instance, {**changes, 'has_draft': True}) if changes else instance


class PrecheckInput(serializers.Serializer):
    project = serializers.IntegerField(min_value=1)
    version = serializers.IntegerField(min_value=1)
    case = serializers.IntegerField(min_value=1, required=False)


class ApplicationSkillViewSet(viewsets.ModelViewSet):
    queryset = ApplicationSkill.objects.all()
    serializer_class = ApplicationSkillSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, IsSystemAdmin]
    filterset_fields = ['project', 'kind']
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    @action(detail=False, methods=['get', 'post'], url_path='preparation-policy')
    def preparation_policy(self, request):
        if request.method == 'GET':
            return Response(platform_preparation())
        settings = PlatformPreparationSerializer(data=request.data)
        settings.is_valid(raise_exception=True)
        SystemSetting.objects.update_or_create(key=PREPARATION_KEY, defaults={
            'value': json.dumps(settings.validated_data), 'description': 'Midscene 前置条件自动准备',
        })
        return Response(settings.validated_data)

    @action(detail=False, methods=['get'])
    def precheck(self, request):
        query = PrecheckInput(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        version = get_object_or_404(Version, pk=data['version'], project_id=data['project'])
        cases = TestCase.objects.filter(project_id=version.project_id, version=version, is_deleted=False)
        if 'case' not in data:
            # Send only the fields needed for the case picker, even for large versions.
            return Response(list(cases.order_by('module', '-pk').values('id', 'module', 'title', 'execution_method')))
        case = get_object_or_404(cases.select_related('test_device').prefetch_related('extra_device_links__device'), pk=data['case'])
        snapshot, issues = prepare_case(case, published_skills(version.project_id, version))
        apply_preparation(snapshot, platform_preparation(), issues=issues)
        return Response({**snapshot, 'issues': issues, 'device': case.test_device_name,
                         'execution_method': case.execution_method})

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        skill = self.get_object()
        if skill.has_draft:
            if skill.kind != ApplicationSkill.Kind.PLATFORM:
                validate_case_version(skill.project, skill.library, skill.software_version)
            published_at = timezone.now()
            revision = {
                'number': len(skill.revisions) + 1,
                'name': skill.name,
                'library': skill.library,
                'kind': skill.kind,
                'module': skill.module,
                'software_version': skill.software_version,
                'body': skill.body,
                'rules': skill.rules,
                'published_at': published_at.isoformat(),
            }
            update_skill(skill, {'has_draft': False, 'revisions': [*skill.revisions, revision]}, published_at)
        return Response(self.get_serializer(skill).data)

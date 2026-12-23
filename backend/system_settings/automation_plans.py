from django.db import transaction
from django.db.models import F, Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.permissions import IsPasswordChangeDone
from .automation_scope import (
    EXECUTION_LIBRARY, MAX_CASES, AutomationScopeInput, CanRunAutomation, TaskConflict,
    accessible_projects, automation_cases, creator_scope,
)
from .models import AutomationPlan, AutomationPlanCase, FailureStrategy
from .midscene_yaml import build_yaml
from .plan_steps import (
    Proposal, fingerprint, model_proposal, prepared_snapshot, source_fields, split_original,
)
from .skill_rules import apply_preparation, matching_skills, platform_preparation, prepare_case, published_skills


class PlanInput(AutomationScopeInput):
    name = serializers.CharField(max_length=120)
    failure_strategy = serializers.ChoiceField(choices=FailureStrategy.choices, required=False)
    cases = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=MAX_CASES)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        ids = list(dict.fromkeys(attrs['cases']))
        cases = automation_cases(attrs['project'], attrs['version']).only('id', 'module', 'title').in_bulk(ids)
        if len(cases) != len(ids):
            raise ValidationError({'cases': '请选择当前执行库版本中的自动化用例。'})
        return {**attrs, 'cases': [cases[key] for key in ids]}


class PlanRevisionInput(serializers.Serializer):
    id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    revision = serializers.IntegerField(min_value=1)


class BatchDeletePlansInput(serializers.Serializer):
    plans = PlanRevisionInput(many=True, allow_empty=False, max_length=1000)

    def validate_plans(self, plans):
        revisions = {plan['id']: plan['revision'] for plan in plans}
        if len(revisions) != len(plans):
            raise ValidationError('请勿重复选择执行计划。')
        return revisions


class ParseInput(serializers.Serializer):
    method = serializers.ChoiceField(choices=['ai', 'original'])
    cases = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=MAX_CASES)
    replace_existing = serializers.BooleanField(default=False)


def validate(schema, request, data):
    serializer = schema(data=data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def check_revision(plan, revision):
    if str(plan.revision) != str(revision):
        raise TaskConflict('计划已变更，请刷新后重试。')


def advance(plan, **changes):
    # Compare and swap inside the same transaction as the item changes.
    values = {'approved_at': None, 'approved_by': None, 'updated_at': timezone.now(), **changes}
    if not AutomationPlan.objects.filter(pk=plan.pk, revision=plan.revision).update(
        revision=F('revision') + 1, **values,
    ):
        raise TaskConflict('计划已变更，请刷新后重试。')
    plan.revision += 1
    for field, value in values.items():
        setattr(plan, field, value)


def set_members(plan, cases):
    items = plan.items.all()
    items.exclude(case_id__in=[case.pk for case in cases]).delete()
    kept = set(items.values_list('case_id', flat=True))
    AutomationPlanCase.objects.bulk_create([
        AutomationPlanCase(plan=plan, case_id=case.pk, title=case.title, module=case.module)
        for case in cases if case.pk not in kept
    ])


def sources(plan, items):
    version = plan.version
    if not version or version.category != EXECUTION_LIBRARY or version.project_id != plan.project_id:
        return {}, []
    cases = automation_cases(plan.project, version).select_related('test_device').prefetch_related(
        'extra_device_links__device'
    ).in_bulk({item.case_id for item in items})
    return cases, published_skills(plan.project, version)


def inspect_item(plan, item, case, skills, detail, preparation=None):
    if not case:
        return {'id': item.case_id, 'module': item.module, 'title': item.title, 'state': 'missing',
                'issues': ['用例或版本已不可用，请编辑计划移除该用例。'], 'risks': [], 'skills': []}
    digest = fingerprint(case, plan.version, matching_skills(case.module, skills))
    state = 'pending' if not item.fingerprint else 'ready' if digest == item.fingerprint else 'stale'
    row = {'id': item.case_id, 'title': case.title, 'module': case.module, 'state': state}
    if detail:
        snapshot, _ = prepare_case(case, skills, for_plan=True)
        issues = []
        if state == 'ready':
            allowed_mode = snapshot['policy']['verification']
            snapshot, issues = prepared_snapshot(case, item, skills)
        apply_preparation(snapshot, preparation, for_plan=True, issues=issues)
        if state == 'ready':
            if not issues:
                row['midscene_yaml'] = build_yaml(snapshot)
            # Keep the verification choice editable after generating the reviewed YAML.
            snapshot['policy']['verification'] = allowed_mode
        row.update(
            source=source_fields(case), steps=item.steps, test_data=item.test_data, method=item.method,
            device_name=case.test_device_name,
            verification=item.verification, risks=item.risks, issues=issues, policy=snapshot['policy'],
            skills=[{key: s[key] for key in ('id', 'kind', 'name', 'number')} for s in snapshot['skills']],
        )
    return row


def describe(plan, detail=False, loaded=None):
    items = list(plan.items.all())
    cases, skills = loaded if loaded is not None else sources(plan, items)
    preparation = platform_preparation() if detail else None
    rows = [inspect_item(plan, item, cases.get(item.case_id), skills, detail, preparation) for item in items]
    done = sum(row['state'] == 'ready' for row in rows)
    if any(row['state'] in ('missing', 'stale') for row in rows):
        state = 'stale'
    elif done < len(items) or not done:
        state = 'draft'
    else:
        state = 'approved' if plan.approved_at else 'review'
    result = {
        'id': plan.pk, 'name': plan.name, 'project': plan.project_id, 'project_name': plan.project.name,
        'failure_strategy': plan.failure_strategy,
        'version': plan.version_id, 'version_name': plan.version.name if plan.version_id else '版本已删除',
        'revision': plan.revision, 'modules': list(dict.fromkeys(row['module'] for row in rows)),
        'case_count': len(rows), 'parsed_count': done, 'status': state, 'updated_at': plan.updated_at,
        'approved_by': plan.approved_by.username if plan.approved_by else '', 'approved_at': plan.approved_at,
    }
    if detail:
        result['items'] = rows
    return result


def approved_cases(project, version, plan_id, revision, *, user):
    plan = get_object_or_404(AutomationPlan.objects.filter(creator_scope(user)), pk=plan_id, project=project, version=version)
    check_revision(plan, revision)
    if not plan.approved_at:
        raise ValidationError({'plan': '请先审核执行计划。'})
    items = list(plan.items.all())
    cases, skills = sources(plan, items)
    prepared = []
    for item in items:
        case = cases.get(item.case_id)
        if not case:
            raise TaskConflict('计划中的用例已不可用，请更新计划。')
        snapshot, issues = prepared_snapshot(case, item, skills)
        if issues or fingerprint(case, version, snapshot['skills']) != item.fingerprint:
            raise TaskConflict(f'用例 #{item.case_id} 或关联 skill 已变更，请更新并重新审核计划。')
        prepared.append((case, snapshot, []))
    if not prepared:
        raise ValidationError({'plan': '执行计划没有可用用例。'})
    return plan, prepared


class AutomationPlanViewSet(viewsets.GenericViewSet):
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone, CanRunAutomation]
    filterset_fields = ['project', 'version']
    serializer_class = PlanInput

    def get_queryset(self):
        return AutomationPlan.objects.filter(creator_scope(self.request.user), project__in=accessible_projects(self.request.user)).select_related(
            'project', 'version', 'approved_by',
        )

    def list(self, request):
        refs = AutomationPlanCase.objects.only('plan', 'case_id', 'fingerprint', 'title', 'module')
        plans = self.filter_queryset(self.get_queryset()).prefetch_related(Prefetch('items', queryset=refs))
        page = self.paginate_queryset(plans)
        visible = page if page is not None else plans
        # Plans for the same version often share most of the same cases and skills.
        groups = {}
        for plan in visible:
            groups.setdefault((plan.project_id, plan.version_id), []).append(plan)
        cache = {key: sources(group[0], (item for plan in group for item in plan.items.all()))
                 for key, group in groups.items()}
        result = [describe(plan, loaded=cache[(plan.project_id, plan.version_id)]) for plan in visible]
        return self.get_paginated_response(result) if page is not None else Response(result)

    def retrieve(self, request, pk=None):
        return Response(describe(self.get_object(), detail=True))

    @action(detail=False, methods=['get'], url_path='options')
    def case_options(self, request):
        scope = validate(AutomationScopeInput, request, request.query_params)
        cases = automation_cases(**scope).order_by('module', 'id').select_related('test_device').only(
            'id', 'title', 'module', 'test_device__name',
        ).prefetch_related('extra_device_links__device')
        return Response([{
            'id': case.pk, 'title': case.title, 'module': case.module,
            'test_device_id': case.test_device_id, 'device_name': case.test_device_name,
        } for case in cases])

    @transaction.atomic
    def create(self, request):
        data = validate(PlanInput, request, request.data)
        cases = data.pop('cases')
        plan = AutomationPlan.objects.create(**data, created_by=request.user)
        set_members(plan, cases)
        return Response(describe(plan, detail=True), status=201)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        plan = self.get_object()
        check_revision(plan, request.data.get('revision'))
        data = validate(PlanInput, request, request.data)
        if plan.project_id != data['project'].pk or plan.version_id != data['version'].pk:
            raise ValidationError({'version': '切换项目或版本时请新建计划。'})
        advance(plan, name=data['name'], failure_strategy=data.get('failure_strategy', plan.failure_strategy))
        set_members(plan, data['cases'])
        return Response(describe(plan, detail=True))

    @transaction.atomic
    def destroy(self, request, pk=None):
        plan = self.get_object()
        check_revision(plan, request.query_params.get('revision'))
        advance(plan)
        plan.delete()
        return Response(status=204)

    @action(detail=False, methods=['post'], url_path='batch-delete')
    @transaction.atomic
    def batch_delete(self, request):
        revisions = validate(BatchDeletePlansInput, request, request.data)['plans']
        plans = self.get_queryset().select_related(None).filter(pk__in=revisions)
        selected = list(plans.select_for_update().only('pk', 'revision').order_by('pk'))
        if len(selected) != len(revisions):
            raise NotFound('执行计划不存在或无权访问，请刷新列表。')
        for plan in selected:
            check_revision(plan, revisions[plan.pk])
        plans.delete()
        return Response({'deleted': len(selected)})

    @action(detail=True, methods=['post'])
    def parse(self, request, pk=None):
        plan = self.get_object()
        check_revision(plan, request.data.get('revision'))
        data = validate(ParseInput, request, request.data)
        ai = data['method'] == 'ai'
        items = list(plan.items.filter(case_id__in=data['cases']))
        cases, skills = sources(plan, items)
        if len(cases) != len(data['cases']) or (ai and len(cases) != 1):
            raise ValidationError({'cases': '请选择计划中有效的用例，AI 每次解析一条。'})
        for item in items:
            case = cases[item.case_id]
            snapshot, _ = prepare_case(case, skills, for_plan=True)
            digest = fingerprint(case, plan.version, snapshot['skills'])
            if item.fingerprint == digest and not data['replace_existing']:
                raise TaskConflict(f'用例 #{case.pk} 已解析，请确认覆盖已保存的步骤后再重新解析。')
            proposal = model_proposal(case, snapshot) if ai else split_original(case, snapshot['policy'])
            item.fingerprint, item.method = digest, data['method']
            item.title, item.module = case.title, case.module
            for field, value in proposal.items():
                setattr(item, field, value)
        # Do not keep a database transaction open during a model request.
        with transaction.atomic():
            advance(plan)
            AutomationPlanCase.objects.bulk_update(items, [
                'fingerprint', 'method', 'title', 'module', 'steps', 'verification', 'test_data', 'risks',
            ])
        return Response({'revision': plan.revision})

    @action(detail=True, methods=['post'], url_path='edit-case')
    @transaction.atomic
    def edit_case(self, request, pk=None):
        plan = self.get_object()
        check_revision(plan, request.data.get('revision'))
        case_id = serializers.IntegerField(min_value=1).run_validation(request.data.get('case'))
        item = get_object_or_404(plan.items, case_id=case_id)
        cases, skills = sources(plan, [item])
        if inspect_item(plan, item, cases.get(case_id), skills, False)['state'] != 'ready':
            raise TaskConflict('请先重新解析当前用例。')
        proposal = validate(Proposal, request, request.data)
        snapshot, _ = prepare_case(cases[case_id], skills, for_plan=True)
        if snapshot['policy']['verification'] not in ('auto', proposal['verification']):
            raise ValidationError({'detail': '验证方式必须遵守已发布的 skill 约束。'})
        for field, value in proposal.items():
            setattr(item, field, value)
        advance(plan)
        item.method = 'manual'
        item.save()
        return Response(describe(plan, detail=True))

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def approve(self, request, pk=None):
        plan = self.get_object()
        check_revision(plan, request.data.get('revision'))
        detail = describe(plan, detail=True)
        if detail['status'] != 'review':
            raise ValidationError({'detail': '请先解析所有未完成或已变更的用例。'})
        for row in detail['items']:
            if row['issues']:
                raise ValidationError({'detail': f"#{row['id']} " + '、'.join(row['issues'])})
            if row['risks'] and request.data.get('confirm_risks') is not True:
                raise ValidationError({'detail': '请核对计划中的风险提示。'})
        advance(plan, approved_by=request.user, approved_at=timezone.now())
        return Response(describe(plan, detail=True))

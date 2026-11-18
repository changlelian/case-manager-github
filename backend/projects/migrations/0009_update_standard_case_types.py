from django.db import migrations


STANDARD = (
    ('functional', '功能'),
    ('performance', '性能'),
    ('compatibility', '兼容性'),
    ('usability', '易用性'),
    ('security', '安全性'),
    ('reliability', '可靠性'),
)
OLD_NAMES = {
    'functional': '功能测试',
    'performance': '性能测试',
    'compatibility': '兼容性测试',
    'usability': '易用性测试',
}
LEGACY_CODES = ('api', 'automation', 'ui')


def update_standard_types(apps, schema_editor):
    Project = apps.get_model('projects', 'Project')
    CaseType = apps.get_model('projects', 'ProjectCaseType')
    for project_id in Project.objects.values_list('id', flat=True).iterator():
        types = {item.code: item for item in CaseType.objects.filter(project_id=project_id)}
        for index, (code, name) in enumerate(STANDARD):
            item = types.get(code)
            if item is None:
                if not CaseType.objects.filter(project_id=project_id, name=name).exists():
                    CaseType.objects.create(
                        project_id=project_id, code=code, name=name,
                        sort_order=index * 10, is_default=not any(
                            existing.is_default for existing in types.values()
                        ) and code == 'functional',
                    )
                continue
            if item.name == OLD_NAMES.get(code) and not CaseType.objects.filter(
                project_id=project_id, name=name
            ).exclude(pk=item.pk).exists():
                item.name = name
                item.save(update_fields=['name'])

        old_default = next((types[code] for code in LEGACY_CODES if code in types and types[code].is_default), None)
        if old_default:
            replacement = CaseType.objects.filter(project_id=project_id, code='functional').first()
            if replacement is None:
                replacement = CaseType.objects.filter(
                    project_id=project_id, code__in=[code for code, _ in STANDARD]
                ).order_by('sort_order', 'id').first()
            if replacement:
                CaseType.objects.filter(pk=old_default.pk).update(is_default=False)
                CaseType.objects.filter(pk=replacement.pk).update(is_enabled=True, is_default=True)

        CaseType.objects.filter(project_id=project_id, code__in=LEGACY_CODES, is_default=False).update(is_enabled=False)


class Migration(migrations.Migration):
    dependencies = [('projects', '0008_seed_project_case_types')]
    operations = [migrations.RunPython(update_standard_types, migrations.RunPython.noop)]

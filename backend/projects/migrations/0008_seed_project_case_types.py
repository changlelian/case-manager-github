from django.db import migrations


STANDARD = (
    ('functional', '功能测试'),
    ('performance', '性能测试'),
    ('compatibility', '兼容性测试'),
    ('usability', '易用性测试'),
    ('api', 'API 测试'),
    ('automation', '自动化测试'),
    ('ui', 'UI 测试'),
)


def seed_existing_projects(apps, schema_editor):
    Project = apps.get_model('projects', 'Project')
    ProjectCaseType = apps.get_model('projects', 'ProjectCaseType')
    batch = []
    for project_id in Project.objects.values_list('id', flat=True).iterator():
        for index, (code, name) in enumerate(STANDARD):
            batch.append(ProjectCaseType(
                project_id=project_id,
                code=code,
                name=name,
                is_default=code == 'functional',
                sort_order=index * 10,
            ))
        if len(batch) >= 700:
            ProjectCaseType.objects.bulk_create(batch, ignore_conflicts=True)
            batch.clear()
    if batch:
        ProjectCaseType.objects.bulk_create(batch, ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [('projects', '0007_alter_version_category_projectcasetype')]
    operations = [migrations.RunPython(seed_existing_projects, migrations.RunPython.noop)]

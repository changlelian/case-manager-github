from .models import ProjectCaseType


STANDARD_CASE_TYPES = (
    ('functional', '功能测试'),
    ('performance', '性能测试'),
    ('compatibility', '兼容性测试'),
    ('usability', '易用性测试'),
    ('api', 'API 测试'),
    ('automation', '自动化测试'),
    ('ui', 'UI 测试'),
)


def seed_project_case_types(project):
    ProjectCaseType.objects.bulk_create([
        ProjectCaseType(
            project=project,
            code=code,
            name=name,
            is_default=code == 'functional',
            sort_order=index * 10,
        )
        for index, (code, name) in enumerate(STANDARD_CASE_TYPES)
    ], ignore_conflicts=True)

from .models import ProjectCaseType


STANDARD_CASE_TYPES = (
    ('functional', '功能'),
    ('performance', '性能'),
    ('compatibility', '兼容性'),
    ('usability', '易用性'),
    ('security', '安全性'),
    ('reliability', '可靠性'),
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

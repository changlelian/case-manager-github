from django.core.management.base import BaseCommand, CommandError
from projects.models import Project
from system_settings.script_packages import publish


class Command(BaseCommand):
    help = '为已同步的 Git 提交发布 Windows 脚本及依赖'

    def add_arguments(self, parser):
        parser.add_argument('project', type=int)
        parser.add_argument('--dependencies')
        parser.add_argument('--rebuild', action='store_true', help='重新打包并验证同一提交的脚本依赖')
        parser.add_argument('--offline', action='store_true')

    def handle(self, project, offline, dependencies, **options):
        try:
            self.stdout.write(str(publish(Project.objects.get(pk=project), offline, dependencies, rebuild=options['rebuild'])))
        except (Project.DoesNotExist, ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc

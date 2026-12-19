from django.apps import AppConfig


class SystemSettingsConfig(AppConfig):
    name = 'system_settings'

    def ready(self):
        from . import automation_files  # register cleanup for cascaded task deletions

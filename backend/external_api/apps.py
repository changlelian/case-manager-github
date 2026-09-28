from django.apps import AppConfig


class ExternalApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'external_api'

    def ready(self):
        from . import change_events  # noqa: F401
        from . import schema  # noqa: F401

from django.db.models.signals import post_save
from django.dispatch import receiver

from .case_types import seed_project_case_types
from .models import Project


@receiver(post_save, sender=Project)
def create_project_case_types(sender, instance, created, **kwargs):
    if created:
        seed_project_case_types(instance)

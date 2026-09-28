import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction


class User(AbstractUser):
    class Roles(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        MANAGER = 'manager', 'Test Manager'
        TESTER = 'tester', 'Tester'
        MEMBER = 'member', 'Member'

    department = models.ForeignKey(
        'orgs.Department', null=True, blank=True, on_delete=models.SET_NULL, related_name='users'
    )
    role = models.CharField(
        max_length=20, choices=Roles.choices, default=Roles.MEMBER, db_index=True
    )
    # Used to invalidate old tokens on new login
    jwt_version = models.UUIDField(default=uuid.uuid4)
    # Force user to change password on next login
    must_change_password = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['username']

    def __str__(self) -> str:  # pragma: no cover - simple display
        return self.username

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)


class UserActivityLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activity_logs')
    action = models.CharField(max_length=128)
    details = models.TextField(blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'User Activity Log'
        verbose_name_plural = 'User Activity Logs'

    def __str__(self):
        return f"{self.user.username} - {self.action} - {self.created_at}"

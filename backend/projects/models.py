import uuid
from django.db import models, transaction


class Project(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        ARCHIVED = 'archived', 'Archived'

    name = models.CharField(max_length=128)
    code = models.CharField(max_length=64, unique=True, blank=True)
    description = models.TextField(blank=True, default='')
    department = models.ForeignKey(
        'orgs.Department', on_delete=models.SET_NULL, related_name='projects',
        null=True, blank=True
    )
    owner = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='owned_projects')
    members = models.ManyToManyField('accounts.User', related_name='joined_projects', blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    start_at = models.DateField(null=True, blank=True)
    end_at = models.DateField(null=True, blank=True)
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Project'
        verbose_name_plural = 'Projects'
        ordering = ['-created_at']

    def __str__(self) -> str:  # pragma: no cover - simple display
        return f'{self.code} - {self.name}'

    def save(self, *args, **kwargs):
        if not self.code:
            # Generate a unique code if not provided
            self.code = str(uuid.uuid4())[:8].upper()
        super().save(*args, **kwargs)


class ProjectCaseType(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='case_types')
    name = models.CharField(max_length=30)
    code = models.CharField(max_length=20)
    description = models.CharField(max_length=255, blank=True, default='')
    is_enabled = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['project', 'code'], name='unique_project_case_type_code'),
            models.UniqueConstraint(fields=['project', 'name'], name='unique_project_case_type_name'),
            models.UniqueConstraint(fields=['project'], condition=models.Q(is_default=True), name='unique_project_default_case_type'),
            models.CheckConstraint(condition=models.Q(is_default=False) | models.Q(is_enabled=True), name='enabled_default_case_type'),
        ]

    def __str__(self):
        return f'{self.project.name}: {self.name}'


class ProjectTestDevice(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='test_devices')
    name = models.CharField(max_length=128)
    description = models.CharField(max_length=255, blank=True, default='')
    is_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [
            models.UniqueConstraint(fields=['project', 'name'], name='unique_project_test_device_name'),
        ]

    def __str__(self):
        return self.name


class Version(models.Model):
    class Status(models.TextChoices):
        PLANNED = 'planned', 'Planned'
        ACTIVE = 'active', 'Active'
        RELEASED = 'released', 'Released'
        ARCHIVED = 'archived', 'Archived'

    class Category(models.TextChoices):
        DEV_LIBRARY = 'dev_library', '执行库'
        TEST_LIBRARY = 'case_library', '基线库'

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='versions')
    name = models.CharField(max_length=64)
    category = models.CharField(
        max_length=20, choices=Category.choices, default=Category.TEST_LIBRARY, db_index=True
    )
    description = models.TextField(blank=True, default='')
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED, db_index=True
    )
    start_date = models.DateField(null=True, blank=True)
    release_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Version'
        verbose_name_plural = 'Versions'
        ordering = ['-created_at']
        unique_together = ['project', 'category', 'name']

    def __str__(self):
        return f'{self.project.name} - {self.get_category_display()} - {self.name}'

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)

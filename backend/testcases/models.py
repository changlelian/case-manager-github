from django.db import models, transaction


class TestCase(models.Model):
    class Priority(models.TextChoices):
        P0 = 'P0', 'P0 - Blocker'
        P1 = 'P1', 'P1 - Critical'
        P2 = 'P2', 'P2 - Major'
        P3 = 'P3', 'P3 - Minor'

    class Status(models.TextChoices):
        PASS = 'pass', 'Pass'
        FAIL = 'fail', 'Fail'
        NA = 'na', 'N/A'
        PENDING = 'pending', 'PEND'

    class ExecutionMethod(models.TextChoices):
        MANUAL = 'manual', '人工'
        AUTOMATED = 'automated', '自动化'

    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='testcases')
    version = models.ForeignKey(
        'projects.Version', on_delete=models.SET_NULL, related_name='testcases', null=True, blank=True
    )
    module = models.CharField(max_length=128, blank=True, default='')
    test_item = models.CharField(max_length=128, blank=True, default='')
    title = models.CharField(max_length=255)
    preconditions = models.TextField(blank=True, default='')
    steps = models.TextField(blank=True, default='')
    test_data = models.TextField(blank=True, default='')
    test_device = models.ForeignKey(
        'projects.ProjectTestDevice', on_delete=models.RESTRICT, related_name='testcases', null=True, blank=True
    )
    expected = models.TextField(blank=True, default='')
    priority = models.CharField(max_length=4, choices=Priority.choices, default=Priority.P2)
    type = models.CharField(max_length=20, default='functional')
    execution_method = models.CharField(
        max_length=12, choices=ExecutionMethod.choices, default=ExecutionMethod.MANUAL
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, related_name='created_testcases'
    )
    updated_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, related_name='updated_testcases'
    )
    assigned_to = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_testcases'
    )
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='deleted_testcases'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Test Case'
        verbose_name_plural = 'Test Cases'
        ordering = ['-created_at']

    def __str__(self) -> str:  # pragma: no cover - simple display
        return self.title

    @property
    def test_devices(self):
        # Keep the first selection in the original FK for existing records and API clients.
        return ([self.test_device] if self.test_device_id else []) + [
            link.device for link in self.extra_device_links.all()
        ]

    @property
    def test_device_ids(self):
        return ([self.test_device_id] if self.test_device_id else []) + [
            link.device_id for link in self.extra_device_links.all()
        ]

    @property
    def test_device_name(self):
        return '、'.join(device.name for device in self.test_devices)

    def replace_extra_devices(self, device_ids):
        self.extra_device_links.all().delete()
        TestCaseExtraDevice.objects.bulk_create([
            TestCaseExtraDevice(test_case=self, device_id=device_id) for device_id in device_ids
        ])
        getattr(self, '_prefetched_objects_cache', {}).pop('extra_device_links', None)

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)


class TestCaseExtraDevice(models.Model):
    test_case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='extra_device_links')
    device = models.ForeignKey('projects.ProjectTestDevice', on_delete=models.RESTRICT)

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['test_case', 'device'], name='unique_case_extra_device'),
        ]


def attachment_upload_path(instance, filename):
    return f'testcases/{instance.test_case.id}/attachments/{filename}'


class TestCaseAttachment(models.Model):
    test_case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to=attachment_upload_path)
    name = models.CharField(max_length=255)
    size = models.IntegerField(help_text='File size in bytes')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']

    def __str__(self):
        return self.name


class TestCaseLog(models.Model):
    test_case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='logs')
    operator = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=50)  # create, update, delete
    content = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)


class TestCaseComment(models.Model):
    test_case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='test_case_comments')
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Test Case Comment'
        verbose_name_plural = 'Test Case Comments'

    def __str__(self):
        return f'{self.author} on {self.test_case}: {self.content[:20]}'

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)

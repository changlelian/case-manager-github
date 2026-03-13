from django.db import models

class SystemSetting(models.Model):
    key = models.CharField(max_length=50, unique=True)
    value = models.TextField(blank=True, default='')
    description = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.key}: {self.value}"

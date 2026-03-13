from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from testcases.models import TestCase
from .models import Notification

@receiver(pre_save, sender=TestCase)
def track_assigned_to_change(sender, instance, **kwargs):
    # This pre_save might not always work as expected if instance is fresh
    # Instead, we can rely on post_save logic more robustly or just fetch old
    if instance.pk:
        try:
            old_instance = TestCase.objects.get(pk=instance.pk)
            instance._old_assigned_to = old_instance.assigned_to
        except TestCase.DoesNotExist:
            instance._old_assigned_to = None
    else:
        instance._old_assigned_to = None

@receiver(post_save, sender=TestCase)
def notify_assignee(sender, instance, created, raw, **kwargs):
    if raw: return
    
    assigned_to = instance.assigned_to
    
    # If no assignee, do nothing
    if not assigned_to:
        return
        
    should_notify = False
    
    if created:
        # New case created and assigned
        should_notify = True
    else:
        # Existing case updated
        # The pre_save signal sets _old_assigned_to on the instance
        old_assigned_to = getattr(instance, '_old_assigned_to', None)
        
        # If we didn't get it from pre_save (e.g. bulk update or some other flow), 
        # we might miss it. But for standard save() it should work.
        if old_assigned_to != assigned_to:
            should_notify = True
            
    if should_notify:
        title = f"新任务分配: {instance.title}"
        message = f"测试用例 '{instance.title}' (ID: {instance.id}) 已分配给您。"
        
        # New Requirement: Jump to the module's test list view
        # Format: /projects/:projectId/testcases?version=:versionId&module=:moduleName&caseId=:caseId
        # We include caseId so frontend can highlight or open drawer if implemented.
        try:
            link = f"/projects/{instance.project.id}/testcases?"
            if instance.version:
                 link += f"version={instance.version.id}&versionName={instance.version.name}&"
            
            if instance.module:
                 link += f"module={instance.module}&"
            
            # Also pass caseId for potential highlighting
            link += f"caseId={instance.id}"
        except Exception as e:
            # Fallback if something is missing
            print(f"Error generating link for notification: {e}")
            link = f"/projects/{instance.project.id}/testcases"

        try:
            print(f"Creating notification for user: {assigned_to.username} (ID: {assigned_to.id})")
            Notification.objects.create(
                recipient=assigned_to,
                title=title,
                message=message,
                link=link
            )
        except Exception as e:
            print(f"Failed to create notification: {e}")

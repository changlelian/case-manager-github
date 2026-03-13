from django.db.models.signals import pre_save
from django.dispatch import receiver
from .models import User

@receiver(pre_save, sender=User)
def set_must_change_password(sender, instance, **kwargs):
    """
    Ensure new users have must_change_password=True.
    """
    if instance.pk is None:  # Creating a new user
        # Exception: Superusers created via command line (createsuperuser) usually set a password immediately.
        # If is_superuser, maybe skip?
        # But even superusers should probably change it if it's "initial".
        # However, createsuperuser asks for password interactively.
        # Let's enforce it for everyone, unless they explicitly set it to False (e.g. in tests).
        # But instance.must_change_password defaults to False in model definition.
        # So `if not instance.must_change_password` will be True for default cases.
        # We should set it to True.
        
        # If user is superuser, we might want to skip this if they are created via CLI?
        # But we can't easily detect CLI vs Web here.
        # Let's just set it to True.
        # Wait, if I run `createsuperuser`, I set a password. Then I log in.
        # If I am forced to change it again, it's annoying but secure.
        # The user said "If password is initial password".
        # We can't know if it's "initial" easily without history.
        # So "New User" = "Must Change".
        instance.must_change_password = True

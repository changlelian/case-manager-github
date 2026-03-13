import os
import django
import sys

# Set up Django environment
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.contrib.auth import get_user_model
from django.apps import apps
from accounts.models import UserActivityLog

def clean_data():
    User = get_user_model()
    
    print("Starting data cleanup...")

    # 1. Delete all non-superuser users
    # This will cascade delete many related objects (e.g., logs, assigned cases)
    print("Deleting non-admin users...")
    # Exclude superusers (admins)
    users_to_delete = User.objects.filter(is_superuser=False)
    count, _ = users_to_delete.delete()
    print(f"Deleted {count} non-admin users.")

    # 2. Delete business data from specific apps
    # We iterate through models to ensure data created by admins or unassigned data is also removed.
    target_apps = ['testcases', 'projects', 'orgs', 'system_settings']
    
    for app_name in target_apps:
        print(f"Cleaning {app_name} app...")
        try:
            app_config = apps.get_app_config(app_name)
            for model in app_config.get_models():
                # Delete all objects in the model
                count, _ = model.objects.all().delete()
                if count > 0:
                    print(f"  Deleted {count} {model.__name__}")
        except LookupError:
            print(f"  App {app_name} not found, skipping.")

    # 3. Clean up UserActivityLog (in accounts app)
    # We didn't include 'accounts' in the loop above to avoid deleting the User model itself
    print("Cleaning user activity logs...")
    count, _ = UserActivityLog.objects.all().delete()
    print(f"  Deleted {count} UserActivityLog")

    # 4. Verify Admin existence
    admins = User.objects.filter(is_superuser=True)
    admin_count = admins.count()
    print(f"Cleanup finished.")
    print(f"Remaining Users: {admin_count} (Admins only)")
    for admin in admins:
        print(f"  - {admin.username} (ID: {admin.id})")

if __name__ == '__main__':
    clean_data()

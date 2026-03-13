
import os
import django
from django.conf import settings

# Configure Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.test import RequestFactory
from accounts.models import User
from accounts.views import UserViewSet
from rest_framework.test import APIRequestFactory, force_authenticate

def test_password_features():
    factory = APIRequestFactory()
    view = UserViewSet.as_view({'post': 'change_password', 'get': 'me'})
    reset_view = UserViewSet.as_view({'post': 'reset_password'})

    # Create users
    admin, _ = User.objects.get_or_create(username='admin_test', role='admin', email='admin@test.com')
    admin.set_password('admin123')
    admin.save()

    user, _ = User.objects.get_or_create(username='user_test', role='member', email='user@test.com')
    user.set_password('user123')
    user.save()

    print("Users created/retrieved")

    # 1. Test Change Password (User)
    print("Testing Change Password...")
    request = factory.post('/users/change-password/', {
        'old_password': 'user123',
        'new_password': 'user456'
    }, format='json')
    force_authenticate(request, user=user)
    response = view(request)
    
    if response.status_code == 200:
        print("Change Password Success")
        user.refresh_from_db()
        if user.check_password('user456'):
            print("Password verification passed")
        else:
            print("Password verification FAILED")
    else:
        print(f"Change Password Failed: {response.data}")

    # 2. Test Reset Password (Admin resets User)
    print("\nTesting Reset Password...")
    request = factory.post(f'/users/{user.id}/reset-password/', {
        'new_password': 'user789'
    }, format='json')
    force_authenticate(request, user=admin)
    response = reset_view(request, pk=user.id)
    
    if response.status_code == 200:
        print("Reset Password Success")
        user.refresh_from_db()
        if user.check_password('user789'):
            print("Password verification passed")
        else:
            print("Password verification FAILED")
    else:
        print(f"Reset Password Failed: {response.data}")

    # 3. Test Permission (User tries to reset Admin)
    print("\nTesting Permission (Member tries to reset Admin)...")
    request = factory.post(f'/users/{admin.id}/reset-password/', {
        'new_password': 'hacked'
    }, format='json')
    force_authenticate(request, user=user)
    response = reset_view(request, pk=admin.id)
    
    if response.status_code == 403:
        print("Permission Check Passed (403 Forbidden)")
    else:
        print(f"Permission Check Failed: Status {response.status_code}")

    # Cleanup
    admin.delete()
    user.delete()

if __name__ == "__main__":
    test_password_features()

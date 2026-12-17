"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework import routers
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.views import UserViewSet
from orgs.views import DepartmentViewSet
from projects.views import ProjectViewSet, ProjectCaseTypeViewSet, ProjectTestDeviceViewSet, VersionViewSet
from testcases.views import TestCaseViewSet, TestCaseAttachmentViewSet, RecycleBinViewSet, TestCaseCommentViewSet
from testcases.custom_assignment import CustomAssignmentViewSet
from notifications.views import NotificationViewSet
from external_api.key_views import AdminKeyActionView, AdminKeyDetailView, AdminKeyView

router = routers.DefaultRouter()
router.register(r'users', UserViewSet, basename='user')
router.register(r'departments', DepartmentViewSet, basename='department')
router.register(r'projects', ProjectViewSet, basename='project')
router.register(r'case-types', ProjectCaseTypeViewSet, basename='case-type')
router.register(r'test-devices', ProjectTestDeviceViewSet, basename='test-device')
router.register(r'versions', VersionViewSet, basename='version')
router.register(r'testcases', TestCaseViewSet, basename='testcase')
router.register(r'custom-assignments', CustomAssignmentViewSet, basename='custom-assignment')
router.register(r'recycle-bin', RecycleBinViewSet, basename='recycle-bin')
router.register(r'attachments', TestCaseAttachmentViewSet, basename='attachment')
router.register(r'comments', TestCaseCommentViewSet, basename='comment')
router.register(r'notifications', NotificationViewSet, basename='notification')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/external/v1/', include('external_api.urls')),
    path('api/external/schema/', SpectacularAPIView.as_view(urlconf='external_api.schema_urls', permission_classes=[AllowAny]), name='external-schema'),
    path('api/external/docs/', SpectacularSwaggerView.as_view(url_name='external-schema', permission_classes=[AllowAny]), name='external-docs'),
    path('api/external-admin/v1/keys', AdminKeyView.as_view(), name='external-admin-keys'),
    path('api/external-admin/v1/keys/<int:key_id>', AdminKeyDetailView.as_view(), name='external-admin-key-detail'),
    path('api/external-admin/v1/keys/<int:key_id>/<str:action>', AdminKeyActionView.as_view(), name='external-admin-key-action'),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/auth/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/system/', include('system_settings.urls')),
    path('api/automation/', include('system_settings.automation_urls')),
    path('api/ai/', include('ai_assistant.urls')),
    path('api/', include(router.urls)),
]

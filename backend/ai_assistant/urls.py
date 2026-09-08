from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AiModelConfigViewSet


router = DefaultRouter()
router.register(r'models', AiModelConfigViewSet, basename='ai-model')

urlpatterns = [
    path('', include(router.urls)),
]

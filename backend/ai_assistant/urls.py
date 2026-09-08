from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AiChatView, AiModelConfigViewSet


router = DefaultRouter()
router.register(r'models', AiModelConfigViewSet, basename='ai-model')

urlpatterns = [
    path('chat/', AiChatView.as_view(), name='ai-chat'),
    path('', include(router.urls)),
]

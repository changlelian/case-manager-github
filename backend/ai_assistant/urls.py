from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AiAssistantQueryView,
    AiAssistantStreamView,
    AiModelConfigViewSet,
    AiSkillViewSet,
)


router = DefaultRouter()
router.register(r'models', AiModelConfigViewSet, basename='ai-model')
router.register(r'skills', AiSkillViewSet, basename='ai-skill')

urlpatterns = [
    path(
        'assistant/query/',
        AiAssistantQueryView.as_view(),
        name='ai-assistant-query',
    ),
    path(
        'assistant/stream/',
        AiAssistantStreamView.as_view(),
        name='ai-assistant-stream',
    ),
    path('', include(router.urls)),
]

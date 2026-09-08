from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AiAssistantQueryView, AiModelConfigViewSet


router = DefaultRouter()
router.register(r'models', AiModelConfigViewSet, basename='ai-model')

urlpatterns = [
    path(
        'assistant/query/',
        AiAssistantQueryView.as_view(),
        name='ai-assistant-query',
    ),
    path('', include(router.urls)),
]

from django.urls import include, path


urlpatterns = [path('api/external/v1/', include('external_api.urls'))]

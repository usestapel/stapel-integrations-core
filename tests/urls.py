from django.urls import include, path

urlpatterns = [
    path("integrations/", include("stapel_integrations_core.urls")),
]

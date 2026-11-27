"""Mount under ``integrations/``: ``/integrations/api/v1/...``."""
from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("stapel_integrations_core.urls_v1")),
]

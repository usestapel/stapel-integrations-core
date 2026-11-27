"""v1 URL set, relative to the ``api/v1/`` mount of ``urls.py``."""
from django.urls import path

from .errors import IntegrationsErrorKeysView
from .views import (
    AvailableConnectionListView,
    ConnectionAccessView,
    ConnectionCheckView,
    ConnectionDetailView,
    ConnectionListCreateView,
    ProviderListView,
)

_ONE = "connections/<uuid:connection_id>"

urlpatterns = [
    path("providers", ProviderListView.as_view(), name="integrations-providers"),
    path("connections", ConnectionListCreateView.as_view(), name="integrations-connections"),
    path("connections/available", AvailableConnectionListView.as_view(), name="integrations-available"),
    path(_ONE, ConnectionDetailView.as_view(), name="integrations-connection"),
    path(f"{_ONE}/access", ConnectionAccessView.as_view(), name="integrations-connection-access"),
    path(f"{_ONE}/check", ConnectionCheckView.as_view(), name="integrations-connection-check"),
    path("error-keys/", IntegrationsErrorKeysView.as_view(), name="integrations-error-keys"),
]

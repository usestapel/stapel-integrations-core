"""HTTP API of stored connections, the same for every integration."""
from __future__ import annotations

import functools

from drf_spectacular.utils import extend_schema
from stapel_core.django.api.errors import StapelResponse
from stapel_core.django.api.permissions import HasWorkspaceMandateIfScoped
from stapel_core.django.api.views import StapelAPIView

from . import services
from .errors import HANDLED_ERRORS, error_response
from .presenters import get_connection_presenter, present_available, present_provider
from .stpl_integrations_providers import all_providers, get_provider
from .stpl_integrations_throttle import IntegrationsThrottle
from .serializers import (
    AvailableConnectionSerializer,
    ConnectionCreateSerializer,
    ConnectionPatchSerializer,
    ConnectionSerializer,
    ProviderSerializer,
    ScopeQuerySerializer,
    UseLevelSerializer,
)

TAG = ["Integrations"]


def maps_errors(method):
    """Translate library errors into the error envelope.

    A view may set ``provider_slug`` so refusals name the right service.
    """

    @functools.wraps(method)
    def wrapper(self, request, *args, **kwargs):
        try:
            return method(self, request, *args, **kwargs)
        except HANDLED_ERRORS as exc:
            provider = get_provider(getattr(self, "provider_slug", ""))
            return error_response(exc, **({"service": provider.title} if provider else {}))

    return wrapper


class IntegrationAPIView(StapelAPIView):
    """Base for these views and for an integration's own pickers."""

    permission_classes = [HasWorkspaceMandateIfScoped]
    provider_slug = ""
    #: Set on a view whose GET reaches a third party.
    throttle_reads = False

    def get_throttles(self):
        throttles = list(super().get_throttles())
        if self.throttle_reads or self.request.method not in ("GET", "HEAD", "OPTIONS"):
            throttles.append(IntegrationsThrottle())
        return throttles

    def many(self, items):
        return StapelResponse(self.get_response_serializer_class()(items, many=True).data)


class _ConnectionView(IntegrationAPIView):
    def one(self, row, status: int = 200):
        self.provider_slug = row.provider
        return self.serialized_response(get_connection_presenter()().present(row), status=status)

    def _scope(self, request) -> dict:
        query = ScopeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data


@extend_schema(tags=TAG)
class ProviderListView(IntegrationAPIView):
    """The installed integrations and the fields of their connection forms."""

    response_serializer_class = ProviderSerializer

    @extend_schema(responses={200: ProviderSerializer(many=True)})
    def get(self, request):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        return self.many([present_provider(p) for p in all_providers()])


@extend_schema(tags=TAG)
class ConnectionListCreateView(_ConnectionView):
    request_serializer_class = ConnectionCreateSerializer
    response_serializer_class = ConnectionSerializer

    @extend_schema(parameters=[ScopeQuerySerializer], responses={200: ConnectionSerializer(many=True)})
    @maps_errors
    def get(self, request):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        rows = services.list_connections(request.user, **self._scope(request))
        presenter = get_connection_presenter()()
        return self.many([presenter.present(row) for row in rows])

    @extend_schema(request=ConnectionCreateSerializer, responses={201: ConnectionSerializer})
    @maps_errors
    def post(self, request):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        body = self.get_request_serializer_class()(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        row = services.create_connection(
            request.user, data.pop("scope_type"), data.pop("scope_id"), **data)
        return self.one(row, status=201)


@extend_schema(tags=TAG)
class AvailableConnectionListView(_ConnectionView):
    """What the caller may use or set access on, without account details."""

    response_serializer_class = AvailableConnectionSerializer

    @extend_schema(parameters=[ScopeQuerySerializer], responses={200: AvailableConnectionSerializer(many=True)})
    @maps_errors
    def get(self, request):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        found = services.list_available(request.user, **self._scope(request))
        return self.many([present_available(row, actions) for row, actions in found])


@extend_schema(tags=TAG)
class ConnectionDetailView(_ConnectionView):
    request_serializer_class = ConnectionPatchSerializer
    response_serializer_class = ConnectionSerializer

    @extend_schema(responses={200: ConnectionSerializer})
    @maps_errors
    def get(self, request, connection_id):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        return self.one(services.get_connection(request.user, connection_id))

    @extend_schema(request=ConnectionPatchSerializer, responses={200: ConnectionSerializer})
    @maps_errors
    def patch(self, request, connection_id):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        body = self.get_request_serializer_class()(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        return self.one(
            services.update_connection(request.user, connection_id, **body.validated_data))

    @extend_schema(responses={204: None})
    @maps_errors
    def delete(self, request, connection_id):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        services.delete_connection(request.user, connection_id)
        return StapelResponse(status=204)


@extend_schema(tags=TAG)
class ConnectionAccessView(_ConnectionView):
    """Choose who may use a connection."""

    request_serializer_class = UseLevelSerializer

    @extend_schema(request=UseLevelSerializer, responses={204: None})
    @maps_errors
    def put(self, request, connection_id):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        body = self.get_request_serializer_class()(data=request.data)
        body.is_valid(raise_exception=True)
        services.set_use_level(request.user, connection_id, body.validated_data["use_level"])
        # No body: whoever sets access need not see the connection's settings.
        return StapelResponse(status=204)


@extend_schema(tags=TAG)
class ConnectionCheckView(_ConnectionView):
    response_serializer_class = ConnectionSerializer

    @extend_schema(request=None, responses={200: ConnectionSerializer})
    @maps_errors
    def post(self, request, connection_id):  # noqa: R007 — settings CRUD and pickers, no user flow of their own
        return self.one(services.check_connection(request.user, connection_id))

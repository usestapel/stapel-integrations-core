"""Serializers of the HTTP API. ``secrets`` is write-only everywhere."""
from rest_framework import serializers
from stapel_core.django.api.serializers import StapelDataclassSerializer

from .dto import AvailableConnectionDTO, ConnectionDTO, ProviderDTO


class ProviderSerializer(StapelDataclassSerializer):
    class Meta:
        dataclass = ProviderDTO


class ConnectionSerializer(StapelDataclassSerializer):
    class Meta:
        dataclass = ConnectionDTO


class AvailableConnectionSerializer(StapelDataclassSerializer):
    class Meta:
        dataclass = AvailableConnectionDTO


class ScopeQuerySerializer(serializers.Serializer):
    scope_type = serializers.CharField(max_length=32)
    scope_id = serializers.CharField(max_length=64)
    provider = serializers.CharField(max_length=40, required=False, allow_blank=True)


class _Values(serializers.DictField):
    child = serializers.CharField(allow_blank=True, trim_whitespace=True, max_length=4000)


class ConnectionCreateSerializer(serializers.Serializer):
    scope_type = serializers.CharField(max_length=32)
    scope_id = serializers.CharField(max_length=64)
    provider = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=120)
    config = _Values(required=False)
    secrets = _Values(required=False, write_only=True)
    use_level = serializers.CharField(max_length=32, required=False, allow_blank=True)


class ConnectionPatchSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    config = _Values(required=False)
    secrets = _Values(required=False, write_only=True)


class UseLevelSerializer(serializers.Serializer):
    use_level = serializers.CharField(max_length=32)

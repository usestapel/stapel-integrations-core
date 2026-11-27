"""The provider registry: what an integration package plugs into the core.

An integration is one :class:`IntegrationProvider` subclass, registered from
its app's ``ready()``. The core stores its connections, guards access and
serves ``GET providers`` — the field list a UI builds the connection form
from — so adding an integration changes nothing here.

::

    class ExampleProvider(IntegrationProvider):
        slug = "example"
        title = "Example"
        fields = (
            Field("workspace_url", "url", required=True, rebinds=True),
            Field("api_token", "secret", required=True),
        )

        def build(self, config, secrets):
            return StapelExampleIntegration(...)

    register_provider(ExampleProvider())
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

KINDS = ("text", "url", "email", "secret")


@dataclass(frozen=True)
class Field:
    """One input of a connection.

    A ``secret`` field is stored encrypted and never returned. ``rebinds``
    marks a field that decides where the secrets are sent or as whom:
    changing it requires the secrets to be typed again. ``read_only`` fields
    are filled by :meth:`IntegrationProvider.check`, never by a user.
    """

    name: str
    kind: str = "text"
    required: bool = False
    rebinds: bool = False
    read_only: bool = False
    label: str = ""
    help: str = ""
    max_length: int = 1000

    @property
    def secret(self) -> bool:
        return self.kind == "secret"


class InvalidField(Exception):
    """A value the provider cannot accept. The message never repeats it."""

    def __init__(self, field: str, reason: str = "") -> None:
        super().__init__(f"{field}: {reason}" if reason else field)
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class CheckResult:
    """``errors`` maps each part of the service to ``""`` or an error code.

    ``ok`` is ``None`` when the service offers no way to check a credential
    without acting. ``config`` updates read-only fields.
    """

    ok: Optional[bool]
    errors: dict
    config: Optional[dict] = None


class IntegrationProvider:
    slug: str = ""
    title: str = ""
    fields: tuple = ()

    def clean(self, config: dict, secrets: dict) -> tuple:
        """Validate and normalise; raise :class:`InvalidField`."""
        return config, secrets

    def build(self, config: dict, secrets: dict):
        """The object host code acts through."""
        raise NotImplementedError

    def check(self, config: dict, secrets: dict) -> CheckResult:
        """Does the credential work? Must not change anything remotely."""
        return CheckResult(ok=None, errors={})

    def field(self, name: str) -> Optional[Field]:
        return next((f for f in self.fields if f.name == name), None)


_REGISTRY: dict = {}


def register_provider(provider: IntegrationProvider) -> None:
    if not provider.slug:
        raise ValueError("a provider needs a slug")
    for item in provider.fields:
        if item.kind not in KINDS:
            raise ValueError(f"{provider.slug}.{item.name}: unknown kind {item.kind!r}")
    existing = _REGISTRY.get(provider.slug)
    if existing is not None and type(existing) is not type(provider):
        raise ValueError(f"provider {provider.slug!r} is already registered")
    _REGISTRY[provider.slug] = provider


def get_provider(slug: str) -> Optional[IntegrationProvider]:
    return _REGISTRY.get(slug)


def all_providers() -> list:
    return [_REGISTRY[slug] for slug in sorted(_REGISTRY)]


__all__ = [
    "CheckResult", "Field", "IntegrationProvider", "InvalidField", "KINDS",
    "all_providers", "get_provider", "register_provider",
]

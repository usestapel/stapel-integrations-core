"""Stored connections: every read and write goes through the access policy.

Host code that acts in a third-party service for a user::

    connection = services.get_connection(request.user, connection_id, USE,
                                         provider="atlassian")
    atlassian = services.open_integration(connection)
"""
from __future__ import annotations

import json

from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from . import stpl_integrations_crypto as crypto
from .stpl_integrations_access import MANAGE, SET_ACCESS, USE, canonical_scope, get_policy
from .conf import integrations_settings
from .models import IntegrationConnection
from .stpl_integrations_net import IntegrationError
from .stpl_integrations_providers import InvalidField, get_provider


class ServiceError(Exception):
    status = 400
    code = "invalid"

    def __init__(self, field: str = "") -> None:
        super().__init__(f"{self.code} {field}".strip())
        self.field = field


class ConnectionNotFound(ServiceError):
    status, code = 404, "connection_not_found"


class Forbidden(ServiceError):
    status, code = 403, "forbidden"


class UnknownProvider(ServiceError):
    code = "unknown_provider"


class InvalidValue(ServiceError):
    code = "invalid_field"


class SecretRequired(ServiceError):
    code = "secret_required"


class NameTaken(ServiceError):
    status, code = 409, "name_taken"


class ConnectionLimit(ServiceError):
    status, code = 409, "connection_limit"


# ── access ───────────────────────────────────────────────────────────


def _actions(user, row) -> frozenset:
    return get_policy().allowed_actions(user, row.scope_type, row.scope_id, row.use_level)


def _require_manage(user, scope_type: str, scope_id: str) -> None:
    if MANAGE not in get_policy().allowed_actions(user, scope_type, scope_id):
        raise Forbidden()


def get_connection(user, connection_id, action: str = MANAGE, *,
                   provider: str = "") -> IntegrationConnection:
    """The row, if *user* may do *action* with it.

    Somebody who may do nothing at all with it gets "not found": ids of other
    scopes are not confirmed to exist.
    """
    row = IntegrationConnection.objects.filter(pk=connection_id).first()
    if row is None or (provider and row.provider != provider):
        raise ConnectionNotFound()
    granted = _actions(user, row)
    if action in granted:
        return row
    if granted:
        raise Forbidden()
    raise ConnectionNotFound()


def list_connections(user, scope_type: str, scope_id, *, provider: str = "") -> list:
    """Full rows, for those who manage the scope's connections."""
    scope_type, scope_id = canonical_scope(scope_type, scope_id)
    _require_manage(user, scope_type, scope_id)
    return list(_scope_rows(scope_type, scope_id, provider))


def list_available(user, scope_type: str, scope_id, *, provider: str = "") -> list:
    """``[(row, actions)]`` for the connections *user* may use or set access on.

    For destination pickers and the "who may use it" screen. Callers must not
    expose the row's config or secrets to a non-manager.
    """
    scope_type, scope_id = canonical_scope(scope_type, scope_id)
    policy = get_policy()
    cache: dict = {}
    found = []
    for row in _scope_rows(scope_type, scope_id, provider):
        if row.use_level not in cache:
            cache[row.use_level] = policy.allowed_actions(user, scope_type, scope_id, row.use_level)
        granted = cache[row.use_level]
        if USE in granted or SET_ACCESS in granted:
            found.append((row, granted))
    return found


def _scope_rows(scope_type: str, scope_id: str, provider: str):
    rows = IntegrationConnection.objects.filter(scope_type=scope_type, scope_id=scope_id)
    return rows.filter(provider=provider) if provider else rows


def _locked(connection_id) -> IntegrationConnection:
    """The row as it is now, locked until the transaction ends."""
    row = IntegrationConnection.objects.select_for_update().filter(pk=connection_id).first()
    if row is None:
        raise ConnectionNotFound()
    return row


def _save(row: IntegrationConnection, fields: list) -> None:
    """Write only *fields*, and never re-create a row deleted meanwhile."""
    try:
        with transaction.atomic():
            row.save(update_fields=[*fields, "updated_at"])
    except IntegrityError as exc:
        raise NameTaken("name") from exc
    except DatabaseError as exc:
        if IntegrationConnection.objects.filter(pk=row.pk).exists():
            raise
        raise ConnectionNotFound() from exc


# ── secrets ──────────────────────────────────────────────────────────


def read_secrets(row: IntegrationConnection) -> dict:
    return json.loads(crypto.decrypt(row.secrets_encrypted))


def _write_secrets(values: dict) -> str:
    return crypto.encrypt(json.dumps(values, sort_keys=True))


def _provider(slug: str):
    provider = get_provider(slug)
    if provider is None:
        raise UnknownProvider("provider")
    return provider


def _split(provider, values: dict, *, secret: bool) -> dict:
    """Stripped, typed values of one kind; unknown and read-only ones refused."""
    out = {}
    for name, value in (values or {}).items():
        field = provider.field(name)
        if field is None:
            # A name we do not know is not repeated back.
            raise InvalidValue("config" if not secret else "secrets")
        if field.read_only or field.secret != secret:
            raise InvalidValue(name)
        if not isinstance(value, str) or len(value) > field.max_length:
            raise InvalidValue(name)
        out[name] = value.strip()
    return out


def _clean(provider, config: dict, secrets: dict) -> tuple:
    for field in provider.fields:
        values = secrets if field.secret else config
        if field.required and not field.read_only and not values.get(field.name):
            if field.secret:
                raise SecretRequired(field.name)
            raise InvalidValue(field.name)
    try:
        return provider.clean(dict(config), dict(secrets))
    except InvalidField as exc:
        raise InvalidValue(exc.field) from exc


def _use_level(value: str) -> str:
    if value not in (integrations_settings.INTEGRATIONS_USE_LEVELS or {}):
        raise InvalidValue("use_level")
    return value


# ── writing ──────────────────────────────────────────────────────────


@sensitive_variables()
def create_connection(user, scope_type: str, scope_id, *, provider: str, name: str,
                      config: dict | None = None, secrets: dict | None = None,
                      use_level: str = "") -> IntegrationConnection:
    scope_type, scope_id = canonical_scope(scope_type, scope_id)
    _require_manage(user, scope_type, scope_id)
    spec = _provider(provider)
    limit = int(integrations_settings.INTEGRATIONS_MAX_PER_SCOPE)
    if _scope_rows(scope_type, scope_id, "").count() >= limit:
        raise ConnectionLimit()
    if not name.strip():
        raise InvalidValue("name")
    config, secrets = _clean(
        spec, _split(spec, config, secret=False), _split(spec, secrets, secret=True))
    level = _use_level(use_level or integrations_settings.INTEGRATIONS_DEFAULT_USE_LEVEL)
    try:
        with transaction.atomic():
            return IntegrationConnection.objects.create(
                provider=spec.slug, scope_type=scope_type, scope_id=scope_id,
                name=name.strip()[:120], config=config,
                secrets_encrypted=_write_secrets(secrets), use_level=level,
                created_by=user.pk,
            )
    except IntegrityError as exc:
        raise NameTaken("name") from exc


@sensitive_variables()
@transaction.atomic
def update_connection(user, connection_id, *, name: str | None = None,
                      config: dict | None = None,
                      secrets: dict | None = None) -> IntegrationConnection:
    """Change a connection; ``config`` and ``secrets`` are partial.

    Changing a ``rebinds`` field needs every required secret again: a stored
    secret is only ever sent where its owner pointed it when typing it in.
    """
    get_connection(user, connection_id, MANAGE)
    row = _locked(connection_id)
    spec = _provider(row.provider)
    new_secrets = {k: v for k, v in _split(spec, secrets, secret=True).items() if v}
    changes = _split(spec, config, secret=False)
    merged = {**row.config, **changes}
    stored = {} if new_secrets else read_secrets(row)
    probe = new_secrets or stored
    if new_secrets:
        required = [f.name for f in spec.fields if f.secret and f.required]
        if any(name_ not in new_secrets for name_ in required):
            stored = read_secrets(row)
        probe = {**stored, **new_secrets}
    cleaned, cleaned_secrets = _clean(spec, merged, probe)
    moved = [
        f for f in spec.fields
        if f.rebinds and not f.secret and cleaned.get(f.name, "") != row.config.get(f.name, "")
    ]
    if moved:
        for field in spec.fields:
            if field.secret and field.required and field.name not in new_secrets:
                raise SecretRequired(field.name)
        cleaned_secrets = {k: v for k, v in cleaned_secrets.items() if k in new_secrets}
    # Values filled by a check describe the old binding.
    if moved or new_secrets:
        for field in spec.fields:
            if field.read_only:
                cleaned.pop(field.name, None)
        row.last_checked_at, row.last_check_ok, row.last_check_errors = None, None, {}
    if name is not None:
        if not name.strip():
            raise InvalidValue("name")
        row.name = name.strip()[:120]
    row.config = cleaned
    written = ["name", "config", "last_checked_at", "last_check_ok", "last_check_errors"]
    # A move drops every secret that was not typed again.
    if new_secrets or moved:
        row.secrets_encrypted = _write_secrets(cleaned_secrets)
        written.append("secrets_encrypted")
    if new_secrets:
        row.created_by = user.pk
        written.append("created_by")
    _save(row, written)
    return row


def set_use_level(user, connection_id, use_level: str) -> IntegrationConnection:
    row = get_connection(user, connection_id, SET_ACCESS)
    row.use_level = _use_level(use_level)
    _save(row, ["use_level"])
    return row


def delete_connection(user, connection_id) -> None:
    get_connection(user, connection_id, MANAGE).delete()


# ── using ────────────────────────────────────────────────────────────


def open_integration(row: IntegrationConnection):
    """The provider's integration object for a row the caller may use."""
    return _provider(row.provider).build(dict(row.config), read_secrets(row))


def check_connection(user, connection_id) -> IntegrationConnection:
    """Ask the provider whether the credential works, and record the answer.

    The answer is dropped if the connection changed while the provider was
    being asked: it describes credentials or an address that are gone.
    """
    asked = get_connection(user, connection_id, MANAGE)
    spec = _provider(asked.provider)
    try:
        result = spec.check(dict(asked.config), read_secrets(asked))
        ok, errors, updates = result.ok, result.errors, result.config
    except IntegrationError as exc:
        ok, errors, updates = False, {spec.slug: exc.code}, None
    with transaction.atomic():
        row = _locked(connection_id)
        if (row.secrets_encrypted, row.config) != (asked.secrets_encrypted, asked.config):
            return row
        row.last_checked_at = timezone.now()
        row.last_check_ok, row.last_check_errors = ok, errors
        for name, value in (updates or {}).items():
            field = spec.field(name)
            if field is not None and not field.secret:
                row.config = {**row.config, name: value}
        _save(row, ["last_checked_at", "last_check_ok", "last_check_errors", "config"])
    return row


__all__ = [
    "ConnectionLimit", "ConnectionNotFound", "Forbidden", "InvalidValue", "MANAGE",
    "NameTaken", "SET_ACCESS", "SecretRequired", "ServiceError", "USE", "UnknownProvider",
    "check_connection", "create_connection", "delete_connection", "get_connection",
    "list_available", "list_connections", "open_integration", "read_secrets",
    "set_use_level", "update_connection",
]

"""Error keys of stapel-integrations-core.

Every integration answers with these: the ``service`` parameter names the
third party. A refusal from a third party is never answered with 401: that
would read as the caller's own session dying.
"""
from stapel_core.django.api.errors import ErrorKeysView, StapelErrorResponse, register_service_errors

from . import stpl_integrations_crypto as crypto
from .stpl_integrations_access import AccessUnavailable
from .stpl_integrations_net import IntegrationError
from .services import ServiceError

ERR_400_INVALID = "error.400.integrations_invalid"
ERR_400_INVALID_FIELD = "error.400.integrations_invalid_field"
ERR_400_SECRET_REQUIRED = "error.400.integrations_secret_required"
ERR_400_UNKNOWN_PROVIDER = "error.400.integrations_unknown_provider"
ERR_403_FORBIDDEN = "error.403.integrations_forbidden"
ERR_404_CONNECTION = "error.404.integrations_connection_not_found"
ERR_409_NAME_TAKEN = "error.409.integrations_name_taken"
ERR_409_CONNECTION_LIMIT = "error.409.integrations_connection_limit"
ERR_409_SECRET_UNREADABLE = "error.409.integrations_secret_unreadable"
ERR_503_ACCESS_UNAVAILABLE = "error.503.integrations_access_unavailable"
ERR_503_NOT_CONFIGURED = "error.503.integrations_not_configured"
# Refusals of the third party.
ERR_400_AUTH_FAILED = "error.400.integrations_auth_failed"
ERR_400_REMOTE_FORBIDDEN = "error.400.integrations_remote_forbidden"
ERR_400_REMOTE_CONFIG = "error.400.integrations_remote_config"
ERR_400_REJECTED = "error.400.integrations_rejected"
ERR_404_REMOTE = "error.404.integrations_remote_not_found"
ERR_429_REMOTE = "error.429.integrations_rate_limited"
ERR_502_UNAVAILABLE = "error.502.integrations_unavailable"
ERR_502_UNKNOWN_OUTCOME = "error.502.integrations_unknown_outcome"

STAPEL_INTEGRATIONS_ERRORS = {
    ERR_400_INVALID: "The request is not valid",
    ERR_400_INVALID_FIELD: "Check the value of the field {field}",
    ERR_400_SECRET_REQUIRED: "Enter {field} again. It is required for a new connection and when the account or address changes",
    ERR_400_UNKNOWN_PROVIDER: "This integration is not installed",
    ERR_403_FORBIDDEN: "You do not have permission to do this with the connection",
    ERR_404_CONNECTION: "Connection not found",
    ERR_409_NAME_TAKEN: "A connection with this name already exists",
    ERR_409_CONNECTION_LIMIT: "The maximum number of connections is reached",
    ERR_409_SECRET_UNREADABLE: "The saved credentials can no longer be read. Enter them again",
    ERR_503_ACCESS_UNAVAILABLE: "We could not check your permissions. Try again in a moment",
    ERR_503_NOT_CONFIGURED: "Integrations are not set up on this server",
    ERR_400_AUTH_FAILED: "{service} did not accept the saved credentials. Check them, or create new ones",
    ERR_400_REMOTE_FORBIDDEN: "The {service} account does not have permission for this action",
    ERR_400_REMOTE_CONFIG: "{service} cannot be reached with these settings",
    ERR_400_REJECTED: "{service} refused the request: {detail}",
    ERR_404_REMOTE: "{service} did not find this item, or the account cannot see it",
    ERR_429_REMOTE: "{service} is limiting requests. Try again later",
    ERR_502_UNAVAILABLE: "{service} is not responding. Try again later",
    ERR_502_UNKNOWN_OUTCOME: "{service} did not confirm the result. Check there before you try again",
}

STAPEL_INTEGRATIONS_REMEDIATION = {
    ERR_400_INVALID: "fix_input",
    ERR_400_INVALID_FIELD: "fix_input",
    ERR_400_SECRET_REQUIRED: "fix_input",
    ERR_400_UNKNOWN_PROVIDER: "verify",
    ERR_403_FORBIDDEN: "contact_support",
    ERR_404_CONNECTION: "verify",
    ERR_409_NAME_TAKEN: "fix_input",
    ERR_409_CONNECTION_LIMIT: "verify",
    ERR_409_SECRET_UNREADABLE: "fix_input",
    ERR_503_ACCESS_UNAVAILABLE: "retry",
    ERR_503_NOT_CONFIGURED: "contact_support",
    ERR_400_AUTH_FAILED: "fix_input",
    ERR_400_REMOTE_FORBIDDEN: "verify",
    ERR_400_REMOTE_CONFIG: "fix_input",
    ERR_400_REJECTED: "fix_input",
    ERR_404_REMOTE: "verify",
    ERR_429_REMOTE: "retry",
    ERR_502_UNAVAILABLE: "retry",
    ERR_502_UNKNOWN_OUTCOME: "verify",
}

register_service_errors(STAPEL_INTEGRATIONS_ERRORS, remediation=STAPEL_INTEGRATIONS_REMEDIATION)

_SERVICE_KEYS = {
    "invalid": ERR_400_INVALID,
    "invalid_field": ERR_400_INVALID_FIELD,
    "secret_required": ERR_400_SECRET_REQUIRED,
    "unknown_provider": ERR_400_UNKNOWN_PROVIDER,
    "forbidden": ERR_403_FORBIDDEN,
    "connection_not_found": ERR_404_CONNECTION,
    "name_taken": ERR_409_NAME_TAKEN,
    "connection_limit": ERR_409_CONNECTION_LIMIT,
}

_REMOTE_KEYS = {
    "auth_failed": ERR_400_AUTH_FAILED,
    "forbidden": ERR_400_REMOTE_FORBIDDEN,
    "invalid_config": ERR_400_REMOTE_CONFIG,
    "rejected": ERR_400_REJECTED,
    "not_found": ERR_404_REMOTE,
    "rate_limited": ERR_429_REMOTE,
    "unavailable": ERR_502_UNAVAILABLE,
    "unknown_outcome": ERR_502_UNKNOWN_OUTCOME,
}

#: Everything :func:`error_response` translates — catch exactly this.
HANDLED_ERRORS = (
    IntegrationError, ServiceError, AccessUnavailable,
    crypto.EncryptionNotConfigured, crypto.SecretUnreadable,
)


def error_response(exc: Exception, *, service: str = "The service"):
    """The unified error envelope for any of :data:`HANDLED_ERRORS`.

    Public so an integration's and a host's own endpoints answer the same way.
    """
    if isinstance(exc, ServiceError):
        key = _SERVICE_KEYS.get(exc.code, ERR_400_INVALID)
        return StapelErrorResponse(exc.status, key, {"field": exc.field} if exc.field else {})
    if isinstance(exc, IntegrationError):
        key = _REMOTE_KEYS.get(exc.code, ERR_502_UNAVAILABLE)
        params = {"service": service}
        if key == ERR_400_REJECTED:
            params["detail"] = exc.detail
        return StapelErrorResponse(int(key.split(".")[1]), key, params)
    if isinstance(exc, AccessUnavailable):
        return StapelErrorResponse(503, ERR_503_ACCESS_UNAVAILABLE, {})
    if isinstance(exc, crypto.EncryptionNotConfigured):
        return StapelErrorResponse(503, ERR_503_NOT_CONFIGURED, {})
    if isinstance(exc, crypto.SecretUnreadable):
        return StapelErrorResponse(409, ERR_409_SECRET_UNREADABLE, {})
    raise exc


class IntegrationsErrorKeysView(ErrorKeysView):
    """The listing the stapel-translate error collector reads."""

    def get_service_errors(self):
        return STAPEL_INTEGRATIONS_ERRORS

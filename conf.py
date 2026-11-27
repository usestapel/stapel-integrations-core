"""Settings namespace ``STAPEL_INTEGRATIONS_CORE``.

Resolution per key: the namespace dict -> a flat Django setting of the same
name -> environment variable -> the default. Because of the flat fallback
every key is prefixed: an unprefixed ``ALLOWED_HOSTS`` would silently read
Django's own.
"""
from stapel_core.conf import AppSettings

DEFAULTS = {
    # ── Secrets at rest ──────────────────────────────────────────────
    # Fernet keys, newest first (a list or a comma-separated string). Empty:
    # the secret STAPEL_INTEGRATIONS_ENCRYPTION_KEY is read through
    # stapel_core.secrets. With neither, no connection can be stored.
    "INTEGRATIONS_ENCRYPTION_KEYS": [],

    # ── Access ───────────────────────────────────────────────────────
    "INTEGRATIONS_ACCESS_POLICY": "stapel_integrations_core.stpl_integrations_access.DefaultAccessPolicy",
    # Workspace roles that see a connection and its settings, and create,
    # change, delete and check it.
    "INTEGRATIONS_MANAGE_ROLES": ["owner"],
    # Workspace roles that choose who may use a connection.
    "INTEGRATIONS_ACCESS_ADMIN_ROLES": ["owner", "admin"],
    # The choices of "who may use it", each a list of workspace roles.
    "INTEGRATIONS_USE_LEVELS": {
        "members": ["owner", "admin", "member"],
        "admins": ["owner", "admin"],
        "owner": ["owner"],
    },
    "INTEGRATIONS_DEFAULT_USE_LEVEL": "members",
    "INTEGRATIONS_MAX_PER_SCOPE": 50,

    # ── Outbound HTTP ────────────────────────────────────────────────
    "INTEGRATIONS_TIMEOUT_SECONDS": 20.0,
    # Retries of reads only. A write is never repeated.
    "INTEGRATIONS_MAX_RETRIES": 2,
    "INTEGRATIONS_MAX_RETRY_AFTER_SECONDS": 30,
    "INTEGRATIONS_MAX_RESPONSE_BYTES": 10 * 1024 * 1024,
    # No retry starts after this long.
    "INTEGRATIONS_DEADLINE_SECONDS": 60,

    # ── Abuse ────────────────────────────────────────────────────────
    # Per user, for every request that writes or reaches a third party.
    # Empty disables it.
    "INTEGRATIONS_THROTTLE_RATE": "60/min",
    "INTEGRATIONS_TRANSPORT": "stapel_integrations_core.stpl_integrations_net.SafeHttpsTransport",
}

integrations_settings = AppSettings(
    "STAPEL_INTEGRATIONS_CORE",
    defaults=DEFAULTS,
    # Names that select code are never read from the environment.
    import_strings=("INTEGRATIONS_ACCESS_POLICY", "INTEGRATIONS_TRANSPORT"),
)

__all__ = ["DEFAULTS", "integrations_settings"]

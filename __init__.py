"""stapel-integrations-core — what every Stapel integration shares.

Public names are exported lazily (PEP 562): importing the package never
imports Django.
"""

_LAZY_EXPORTS = {
    "ApiClient": ".stpl_integrations_net",
    "IntegrationError": ".stpl_integrations_net",
    "AuthError": ".stpl_integrations_net",
    "ConfigError": ".stpl_integrations_net",
    "NotFoundError": ".stpl_integrations_net",
    "PermissionDeniedError": ".stpl_integrations_net",
    "RateLimited": ".stpl_integrations_net",
    "RejectedError": ".stpl_integrations_net",
    "Unavailable": ".stpl_integrations_net",
    "UnknownOutcome": ".stpl_integrations_net",
    "IntegrationProvider": ".stpl_integrations_providers",
    "Field": ".stpl_integrations_providers",
    "InvalidField": ".stpl_integrations_providers",
    "CheckResult": ".stpl_integrations_providers",
    "register_provider": ".stpl_integrations_providers",
    "integrations_settings": ".conf",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name):
    if name in _LAZY_EXPORTS:
        from importlib import import_module

        value = getattr(import_module(_LAZY_EXPORTS[name], __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__))

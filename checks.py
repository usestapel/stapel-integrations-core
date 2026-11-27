"""System checks: configurations that boot cleanly and cannot work."""
from django.core import checks

from .conf import integrations_settings


@checks.register(checks.Tags.security)
def check_integrations_settings(app_configs, **kwargs):
    from . import stpl_integrations_crypto as crypto

    problems = []
    if not crypto.is_configured():
        problems.append(checks.Warning(
            "No usable encryption key: integration connections cannot be stored.",
            hint="Set STAPEL_INTEGRATIONS_CORE['INTEGRATIONS_ENCRYPTION_KEYS'] or the secret "
                 f"{crypto.SECRET_NAME} (cryptography.fernet.Fernet.generate_key()).",
            id="stapel_integrations_core.W001",
        ))
    levels = integrations_settings.INTEGRATIONS_USE_LEVELS or {}
    if integrations_settings.INTEGRATIONS_DEFAULT_USE_LEVEL not in levels:
        problems.append(checks.Error(
            "INTEGRATIONS_DEFAULT_USE_LEVEL is not one of INTEGRATIONS_USE_LEVELS.",
            id="stapel_integrations_core.E001",
        ))
    return problems

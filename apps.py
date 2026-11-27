from django.apps import AppConfig


class IntegrationsCoreConfig(AppConfig):
    name = "stapel_integrations_core"
    label = "integrations"
    verbose_name = "Integrations"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # Import-time registration: comm actions, checks, error keys.
        from stapel_core.gdpr import gdpr_registry

        from . import actions, checks, errors  # noqa: F401
        from .gdpr import IntegrationsGDPRProvider

        if IntegrationsGDPRProvider.section not in gdpr_registry.sections:
            gdpr_registry.register(IntegrationsGDPRProvider())

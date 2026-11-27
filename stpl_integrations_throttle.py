"""One per-user budget for requests that write or reach a third party.

Without it a connection check is a credential-testing tool and a test message
a way to flood somebody's channel.
"""
from rest_framework.throttling import SimpleRateThrottle

from .conf import integrations_settings


class IntegrationsThrottle(SimpleRateThrottle):
    scope = "stapel_integrations"

    def get_rate(self):
        return integrations_settings.INTEGRATIONS_THROTTLE_RATE or None

    def get_cache_key(self, request, view):
        user_id = getattr(request.user, "pk", None)
        if user_id is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": user_id}

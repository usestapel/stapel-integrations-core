"""GDPR handler: the secrets of a connection are one person's credential.

Erasing a user deletes every connection whose secrets they entered, workspace
ones included: it acts in the third-party service under their name.
"""
from __future__ import annotations

from django.db.models import Q
from stapel_core.gdpr import GDPRProvider


def _rows(user_id):
    from .models import SCOPE_USER, IntegrationConnection
    from .stpl_integrations_access import canonical_scope

    return IntegrationConnection.objects.filter(
        Q(created_by=user_id)
        | Q(scope_type=SCOPE_USER, scope_id=canonical_scope(SCOPE_USER, user_id)[1])
    )


class IntegrationsGDPRProvider(GDPRProvider):
    section = "integrations"

    def export(self, user_id) -> dict:
        return {
            "connections": [
                {
                    "id": str(row.id), "provider": row.provider, "name": row.name,
                    "config": row.config, "created_at": row.created_at.isoformat(),
                }
                for row in _rows(user_id)
            ]
        }

    def delete(self, user_id) -> None:
        _rows(user_id).delete()

    def anonymize(self, user_id) -> None:
        self.delete(user_id)

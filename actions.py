"""comm Actions this module reacts to. Both handlers are idempotent."""
from django.db import IntegrityError, transaction
from stapel_core.comm import on_action


@on_action("user.deleted")
def handle_user_deleted(event):
    """Delete the erased person's credentials (GDPR Art. 17)."""
    from .gdpr import IntegrationsGDPRProvider

    user_id = (event.payload or {}).get("user_id")
    if user_id:
        IntegrationsGDPRProvider().delete(user_id)


@on_action("user.merged")
def handle_user_merged(event):
    """Move a merged-away account's connections to the surviving one."""
    from .models import SCOPE_USER, IntegrationConnection

    payload = event.payload or {}
    old, new = payload.get("from_user_id"), payload.get("into_user_id")
    if not old or not new:
        return
    IntegrationConnection.objects.filter(created_by=old).update(created_by=new)
    for row in IntegrationConnection.objects.filter(scope_type=SCOPE_USER, scope_id=str(old)):
        row.scope_id = str(new)
        try:
            with transaction.atomic():
                row.save(update_fields=["scope_id"])
        except IntegrityError:
            row.name = f"{row.name[:100]} ({str(old)[:8]})"
            row.save(update_fields=["scope_id", "name"])

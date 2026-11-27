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
@transaction.atomic
def handle_user_merged(event):
    """Move a merged-away account's connections to the surviving one."""
    from .models import SCOPE_USER, IntegrationConnection
    from .stpl_integrations_access import canonical_scope

    payload = event.payload or {}
    old, new = payload.get("from_user_id"), payload.get("into_user_id")
    if not old or not new:
        return
    old, new = canonical_scope(SCOPE_USER, old)[1], canonical_scope(SCOPE_USER, new)[1]
    IntegrationConnection.objects.filter(created_by=old).update(created_by=new)
    for row in IntegrationConnection.objects.filter(scope_type=SCOPE_USER, scope_id=old):
        row.scope_id = new
        try:
            with transaction.atomic():
                row.save(update_fields=["scope_id"])
        except IntegrityError:
            # The row's own id: unique however often names collide.
            row.name = f"{row.name[:80]} ({row.id.hex})"
            row.save(update_fields=["scope_id", "name"])

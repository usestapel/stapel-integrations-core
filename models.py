"""One table: the stored connections of every integration.

A connection belongs to a *scope* — ``("workspace", <id>)``,
``("user", <id>)`` or whatever a host's access policy understands. Who may
see, manage and use it is that policy's answer (``access.py``).
"""
import uuid

from django.db import models
from stapel_core.access import access

SCOPE_WORKSPACE = "workspace"
SCOPE_USER = "user"


@access.sensitive  # holds a credential for a third-party account
class IntegrationConnection(models.Model):
    #: Connection id.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    #: A slug of the provider registry (``providers.py``).
    provider = models.CharField(max_length=40)
    #: workspace, user, or a host's own kind.
    scope_type = models.CharField(max_length=32)
    #: Id of the scope.
    scope_id = models.CharField(max_length=64)
    #: The owner's label.
    name = models.CharField(max_length=120)

    #: The provider's non-secret fields.
    config = models.JSONField(default=dict, blank=True)
    #: Fernet ciphertext of the JSON of the secret fields. Never serialized.
    secrets_encrypted = models.TextField()
    #: Who in the scope may act through it: a key of INTEGRATIONS_USE_LEVELS.
    use_level = models.CharField(max_length=32, default="members")

    #: FK-less id of the user who entered the secrets (they are their own).
    created_by = models.UUIDField(null=True, blank=True, db_index=True)
    #: When it was stored.
    created_at = models.DateTimeField(auto_now_add=True)
    #: Last change.
    updated_at = models.DateTimeField(auto_now=True)

    #: Last credential check.
    last_checked_at = models.DateTimeField(null=True, blank=True)
    #: None = never checked, or the service offers no harmless check.
    last_check_ok = models.BooleanField(null=True, blank=True)
    #: {part of the service: error code or empty}.
    last_check_errors = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [models.Index(fields=["scope_type", "scope_id"], name="integ_conn_scope_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["scope_type", "scope_id", "provider", "name"],
                name="integ_conn_name_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider}: {self.name}"

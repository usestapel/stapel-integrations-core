"""Who may see, manage and use a connection — one swappable policy.

The default:

* a ``user`` connection belongs to that user alone;
* in a ``workspace``, **managing** a connection (see its settings, create,
  change, delete, check) is for ``INTEGRATIONS_MANAGE_ROLES`` (the owner);
* **choosing who may use it** is for ``INTEGRATIONS_ACCESS_ADMIN_ROLES``
  (owner and admins), who need not see its settings;
* **using** it follows that per-connection choice, one of
  ``INTEGRATIONS_USE_LEVELS`` (members by default);
* any other scope type is refused, and staff get nothing special.

A host with its own rules subclasses and points ``INTEGRATIONS_ACCESS_POLICY``
at it.
"""
from __future__ import annotations

import uuid
from typing import Optional

from stapel_core.comm import call
from stapel_core.comm.exceptions import CommError

from .conf import integrations_settings
from .models import SCOPE_USER, SCOPE_WORKSPACE

MANAGE = "manage"
SET_ACCESS = "set_access"
USE = "use"
ACTIONS = (MANAGE, SET_ACCESS, USE)


class AccessUnavailable(Exception):
    """The role could not be asked for. The caller answers 503, never "yes"."""


class DefaultAccessPolicy:
    def allowed_actions(self, user, scope_type: str, scope_id: str,
                        use_level: Optional[str] = None) -> frozenset:
        """Every action *user* may take. ``use_level`` is the connection's
        choice; without one, ``USE`` is not answered."""
        user_id = getattr(user, "pk", None)
        if user_id is None:
            return frozenset()
        if scope_type == SCOPE_USER:
            return frozenset(ACTIONS) if str(user_id) == str(scope_id) else frozenset()
        if scope_type != SCOPE_WORKSPACE:
            return frozenset()
        role = self.workspace_role(user_id, scope_id)
        if not role:
            return frozenset()
        granted = set()
        if role in (integrations_settings.INTEGRATIONS_MANAGE_ROLES or ()):
            granted.add(MANAGE)
        if role in (integrations_settings.INTEGRATIONS_ACCESS_ADMIN_ROLES or ()):
            granted.add(SET_ACCESS)
        levels = integrations_settings.INTEGRATIONS_USE_LEVELS or {}
        if use_level and role in (levels.get(use_level) or ()):
            granted.add(USE)
        return frozenset(granted)

    def workspace_role(self, user_id, workspace_id):
        """The member's role, or ``None`` for a non-member."""
        try:
            workspace = str(uuid.UUID(str(workspace_id)))
            member = str(uuid.UUID(str(user_id)))
        except ValueError:
            return None
        try:
            answer = call(
                "workspaces.check_membership", {"workspace_id": workspace, "user_id": member}
            )
        except CommError as exc:
            raise AccessUnavailable(str(exc)) from exc
        if not (answer or {}).get("is_member"):
            return None
        return answer.get("role")


def get_policy() -> DefaultAccessPolicy:
    policy = integrations_settings.INTEGRATIONS_ACCESS_POLICY
    return policy() if isinstance(policy, type) else policy


def canonical_scope(scope_type: str, scope_id) -> tuple:
    """One spelling per scope, so a UUID in capitals is the same scope."""
    text = str(scope_id).strip()
    try:
        text = str(uuid.UUID(text))
    except ValueError:
        pass
    return str(scope_type).strip(), text


__all__ = [
    "ACTIONS", "AccessUnavailable", "DefaultAccessPolicy", "MANAGE", "SET_ACCESS", "USE",
    "canonical_scope", "get_policy",
]

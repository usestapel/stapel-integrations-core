"""Response DTOs. None of them can carry a secret."""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class FieldDTO:
    """One input of an integration's connection form."""

    name: str
    kind: str
    required: bool
    rebinds: bool
    read_only: bool
    label: str
    help: str
    max_length: int


@dataclass
class ProviderDTO:
    """An installed integration and its form fields."""

    slug: str
    title: str
    fields: list[FieldDTO] = field(default_factory=list)


@dataclass
class ConnectionDTO:
    """A stored connection as its manager sees it. Never carries a secret."""

    id: str
    provider: str
    scope_type: str
    scope_id: str
    name: str
    config: dict
    use_level: str
    created_at: str
    updated_at: str
    last_checked_at: Optional[str]
    last_check_ok: Optional[bool]
    last_check_errors: dict


@dataclass
class AvailableConnectionDTO:
    """What a non-manager sees: enough to choose it, nothing about the account."""

    id: str
    provider: str
    name: str
    use_level: str
    can_use: bool
    can_set_access: bool
    can_manage: bool

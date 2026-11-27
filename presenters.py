"""The one place response DTOs are built; hosts may swap the connection one."""
from stapel_core.django.swappable import declare_swap, get_presenter

from .stpl_integrations_access import MANAGE, SET_ACCESS, USE
from .dto import AvailableConnectionDTO, ConnectionDTO, FieldDTO, ProviderDTO

CONNECTION_PRESENTER_KEY = "STAPEL_INTEGRATIONS_CORE_CONNECTION_PRESENTER"
DEFAULT_CONNECTION_PRESENTER = "stapel_integrations_core.presenters.ConnectionPresenter"
declare_swap(CONNECTION_PRESENTER_KEY, DEFAULT_CONNECTION_PRESENTER)


def _stamp(value):
    return value.isoformat() if value else None


class ConnectionPresenter:
    def present(self, row) -> ConnectionDTO:
        return ConnectionDTO(
            id=str(row.id), provider=row.provider, scope_type=row.scope_type,
            scope_id=row.scope_id, name=row.name, config=row.config, use_level=row.use_level,
            created_at=_stamp(row.created_at), updated_at=_stamp(row.updated_at),
            last_checked_at=_stamp(row.last_checked_at), last_check_ok=row.last_check_ok,
            last_check_errors=row.last_check_errors,
        )


def get_connection_presenter() -> type:
    return get_presenter(CONNECTION_PRESENTER_KEY, default=DEFAULT_CONNECTION_PRESENTER)


def present_available(row, actions) -> AvailableConnectionDTO:
    return AvailableConnectionDTO(
        id=str(row.id), provider=row.provider, name=row.name, use_level=row.use_level,
        can_use=USE in actions, can_set_access=SET_ACCESS in actions,
        can_manage=MANAGE in actions,
    )


def present_provider(provider) -> ProviderDTO:
    return ProviderDTO(
        slug=provider.slug, title=provider.title,
        fields=[
            FieldDTO(f.name, f.kind, f.required, f.rebinds, f.read_only, f.label, f.help, f.max_length)
            for f in provider.fields
        ],
    )

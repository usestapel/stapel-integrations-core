# stapel-integrations-core

Shared base of Stapel integrations: stored connections with encrypted secrets, per-workspace access, guarded outbound HTTP and a provider registry.

## Install

```bash
pip install stapel-integrations-core stapel-atlassian  # plus the integrations you need
```

```python
INSTALLED_APPS += ["stapel_integrations_core", "stapel_atlassian"]
urlpatterns += [path("integrations/", include("stapel_integrations_core.urls"))]
STAPEL_INTEGRATIONS_CORE = {"INTEGRATIONS_ENCRYPTION_KEYS": [FERNET_KEY]}  # or the secret STAPEL_INTEGRATIONS_ENCRYPTION_KEY
```

Run `migrate`. The default workspace policy asks the comm function `workspaces.check_membership`.

## Use

```python
from stapel_integrations_core import services

row = services.get_connection(request.user, connection_id, services.USE, provider="atlassian")
site = services.open_integration(row)
```

See `MODULE.md` for the contract, `CONFIG.MD` for settings, `llms.txt` for agents.

MIT licensed.

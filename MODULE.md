# MODULE.md — stapel-integrations-core

## Model
`IntegrationConnection` (app label `integrations`): provider, scope_type, scope_id, name, config (JSON, non-secret), secrets_encrypted, use_level, check results.

## HTTP (`/integrations/api/v1/`)
| Route | Who |
|---|---|
| `GET providers` | any signed-in user: installed integrations and their form fields |
| `GET, POST connections?scope_type&scope_id` | managers |
| `GET connections/available` | what the caller may use or set access on; no account details |
| `GET, PATCH, DELETE connections/<id>` | managers |
| `PUT connections/<id>/access` `{use_level}` | access administrators |
| `POST connections/<id>/check` | managers |

A caller with no rights on a connection gets 404.

## Default access (workspace scope)
Manage: owner. Choose who may use: owner, admin. Use: the connection's `use_level` — `members` (owner, admin, member; default), `admins`, `owner`. Viewers never use. A `user` scope belongs to that user. Unknown scope types are refused. A failing role lookup answers 503.

## Security
- Outbound: https:443, public addresses only, validated IP is the one dialled, no redirects, capped responses, reads retried, writes never.
- Secrets: Fernet, key rotation with `manage.py integrations_rotate_keys`.
- Changing a field marked `rebinds` requires every secret again.
- GDPR: erasing a user deletes the connections whose secrets they entered. `user.merged` re-parents.

- A label that reads as an address of another site is shown as the real one. For text you do not trust, `escape()` it first so it cannot make links of its own.
- Host duties: turn on CSRF protection for cookie authentication (`STAPEL_JWT_COOKIE_CSRF`). Name resolution is bounded only by the system resolver.

## Seams
`INTEGRATIONS_ACCESS_POLICY`, `INTEGRATIONS_TRANSPORT`, the provider registry, `STAPEL_INTEGRATIONS_CORE_CONNECTION_PRESENTER`.

## Not here
Delivery queues and export history: the host decides what it sends and records it.

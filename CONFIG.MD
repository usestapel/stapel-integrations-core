# CONFIG.MD — stapel-integrations-core

Keys live in `STAPEL_INTEGRATIONS_CORE`. Resolution: dict → flat Django setting of the same name → environment → default; hence the prefix on every key.

| Key | Default | Meaning |
|---|---|---|
| `INTEGRATIONS_ENCRYPTION_KEYS` | `[]` | Fernet keys, newest first. Empty: the secret `STAPEL_INTEGRATIONS_ENCRYPTION_KEY`. Without either nothing is stored. |
| `INTEGRATIONS_ACCESS_POLICY` | `…DefaultAccessPolicy` | Who may do what. Not read from the environment. |
| `INTEGRATIONS_MANAGE_ROLES` | `["owner"]` | Roles that manage connections. |
| `INTEGRATIONS_ACCESS_ADMIN_ROLES` | `["owner","admin"]` | Roles that choose who may use one. |
| `INTEGRATIONS_USE_LEVELS` | members / admins / owner | Choices and their roles. |
| `INTEGRATIONS_DEFAULT_USE_LEVEL` | `"members"` | Level of a new connection. |
| `INTEGRATIONS_MAX_PER_SCOPE` | `50` | Cap per scope. |
| `INTEGRATIONS_TIMEOUT_SECONDS` | `20.0` | Per request. |
| `INTEGRATIONS_MAX_RETRIES` | `2` | Reads only. |
| `INTEGRATIONS_MAX_RETRY_AFTER_SECONDS` | `30` | Longest honoured wait. |
| `INTEGRATIONS_MAX_RESPONSE_BYTES` | `10485760` | Response cap. |
| `INTEGRATIONS_TRANSPORT` | `…SafeHttpsTransport` | For an egress proxy or tests. Not read from the environment. |
| `INTEGRATIONS_DEADLINE_SECONDS` | `60` | No retry starts after this long. One attempt is also cut at three times the timeout. |
| `INTEGRATIONS_THROTTLE_RATE` | `"60/min"` | Per user, for writes and calls to third parties. Empty disables. |

# Changelog

## 0.1.1

Security fixes from an independent review of 0.1.0. Upgrade before use.

- A connection check no longer writes back a configuration that changed while it ran (a new secret could be sent to the old address).
- An update no longer reverts a concurrent access change, or re-creates a connection deleted or erased meanwhile.
- Outbound requests have an overall deadline; retries stop after `INTEGRATIONS_DEADLINE_SECONDS`.
- Markdown parsing is bounded (input size, nesting, scan cost).
- A link label that names another site is replaced by the real address; `escape()` no longer alters bare URLs.
- Writes and calls that reach a third party are throttled per user (`INTEGRATIONS_THROTTLE_RATE`).
- Malformed host names and unknown field names are refused instead of raising.
- Moving a connection drops optional secrets; account merge accepts any UUID spelling.

## 0.1.0

First release: shared base of Stapel integrations: stored connections with encrypted secrets, per-workspace access, guarded outbound HTTP and a provider registry.

"""Guarded HTTP for integrations that act with somebody's stored credential.

An integration's address is often typed in by a user and dialled by the
server with that user's secret, so :class:`SafeHttpsTransport`:

* speaks https on port 443 only;
* resolves the name, refuses any non-public address, and connects to the
  address it validated;
* never follows a redirect — credentials go to the address they were meant
  for and nowhere else;
* caps what it reads.

:class:`ApiClient` adds the rules every integration needs. Reads are retried
on 429, 5xx and network failures. **Writes are never retried**: when the
outcome of a write cannot be known (the connection died after the request
left, or the server answered 5xx), :class:`UnknownOutcome` is raised so a
caller never creates the same thing twice. Configured secrets are removed
from every error text.
"""
from __future__ import annotations

import http.client
import ipaddress
import json as jsonlib
import re
import socket
import ssl
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Optional
from urllib.parse import quote, urlencode, urlsplit

from stapel_core.net.safe_fetch import ip_is_forbidden

_SAFE_METHODS = frozenset({"GET", "HEAD"})
_DETAIL_LIMIT = 500
_HOSTNAME = re.compile(r"^(?=.{1,253}$)[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})*$")


# ── errors ───────────────────────────────────────────────────────────


class IntegrationError(Exception):
    """Base class. ``code`` is stable; ``detail`` is the service's own text."""

    code = "integration_error"
    retryable = False

    def __init__(self, detail: str = "", *, status: Optional[int] = None,
                 retry_after: Optional[float] = None) -> None:
        super().__init__(detail or self.code)
        self.detail = detail
        self.status = status
        self.retry_after = retry_after


class ConfigError(IntegrationError):
    """The address or the credentials cannot be used at all."""

    code = "invalid_config"


class AuthError(IntegrationError):
    """The credential was not accepted."""

    code = "auth_failed"


class PermissionDeniedError(IntegrationError):
    """The remote account may not do this."""

    code = "forbidden"


class NotFoundError(IntegrationError):
    """Absent, or invisible to the remote account."""

    code = "not_found"


class RejectedError(IntegrationError):
    """The service refused the request itself."""

    code = "rejected"


class RateLimited(IntegrationError):
    """Nothing was applied; try again later."""

    code = "rate_limited"
    retryable = True


class Unavailable(IntegrationError):
    """The service could not be reached, or a read kept failing."""

    code = "unavailable"
    retryable = True


class UnknownOutcome(IntegrationError):
    """A write may or may not have been applied. Do not repeat it blindly."""

    code = "unknown_outcome"


# ── transport ────────────────────────────────────────────────────────


@dataclass
class RawResponse:
    status: int
    headers: dict
    body: bytes


class TransportFailure(Exception):
    """No status code came back. ``sent`` — the request may have arrived."""

    def __init__(self, message: str, *, sent: bool) -> None:
        super().__init__(message)
        self.sent = sent


class SafeHttpsTransport:
    """One https request to a validated public address. No redirects.

    A socket timeout only bounds the silence between bytes, so a watchdog
    also closes the connection after ``DEADLINE_FACTOR * timeout`` in total.
    Name resolution is bounded by the system resolver only.
    """

    DEADLINE_FACTOR = 3

    def send(self, method: str, host: str, target: str, headers: Mapping[str, str],
             body: Optional[bytes], *, timeout: float, max_response_bytes: int) -> RawResponse:
        address = self._resolve(host)
        try:
            raw = socket.create_connection((address, 443), timeout=timeout)
            try:
                sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            except BaseException:
                raw.close()
                raise
        except (OSError, ssl.SSLError) as exc:
            raise TransportFailure(f"cannot connect: {type(exc).__name__}", sent=False) from exc
        connection = http.client.HTTPSConnection(host, 443, timeout=timeout)
        connection.sock = sock
        expired = threading.Event()

        def expire() -> None:
            expired.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        watchdog = threading.Timer(timeout * self.DEADLINE_FACTOR, expire)
        watchdog.daemon = True
        watchdog.start()
        try:
            connection.request(method, target, body=body, headers=dict(headers))
            response = connection.getresponse()
            payload = response.read(max_response_bytes + 1)
            if expired.is_set():
                # A cut-off body can look complete.
                raise TransportFailure("the request took too long", sent=True)
            if len(payload) > max_response_bytes:
                raise TransportFailure("the response is larger than allowed", sent=True)
            return RawResponse(
                response.status,
                {k.lower(): v for k, v in response.getheaders()},
                payload,
            )
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            # The type only: an exception's text can quote the request line.
            raise TransportFailure(f"request failed: {type(exc).__name__}", sent=True) from exc
        finally:
            watchdog.cancel()
            connection.close()

    def _resolve(self, host: str) -> str:
        try:
            infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        except (socket.gaierror, UnicodeError) as exc:
            raise TransportFailure(f"cannot resolve {host}", sent=False) from exc
        addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
        if not addresses:
            raise TransportFailure(f"cannot resolve {host}", sent=False)
        if any(ip_is_forbidden(ip) for ip in addresses):
            raise ConfigError(f"{host} resolves to a non-public address")
        return str(addresses[0])


# ── helpers ──────────────────────────────────────────────────────────


def host_allowed(host: str, allowed) -> bool:
    """Exact hosts, or suffixes that start with a dot."""
    for entry in allowed:
        entry = str(entry).strip().lower()
        if entry.startswith("."):
            if host.endswith(entry) and len(host) > len(entry):
                return True
        elif host == entry:
            return True
    return False


def parse_https_url(url: str, allowed_hosts):
    """``urlsplit`` of an https URL on an allowed host, else :class:`ConfigError`.

    The error text never repeats the URL: for some services it is the secret.
    """
    text = (url or "").strip()
    if any(ord(c) <= 0x20 or ord(c) == 0x7F or c == "\\" for c in text):
        raise ConfigError("the URL contains a space or a control character")
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:
        raise ConfigError("the URL is malformed") from exc
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https":
        raise ConfigError("the URL must be https")
    if parts.username is not None or parts.password is not None:
        raise ConfigError("the URL must not carry credentials")
    if port not in (None, 443):
        raise ConfigError("the URL must use the default https port")
    if not _HOSTNAME.match(host) or not host_allowed(host, allowed_hosts):
        raise ConfigError("this host is not allowed for this integration")
    return parts


def path_segment(value: Any) -> str:
    """Quote one caller-supplied path segment (an issue key, a record id)."""
    text = str(value).strip()
    if text in ("", ".", ".."):
        raise RejectedError(f"invalid identifier {text!r}")
    return quote(text, safe="")


def multipart(filename: str, data: bytes, content_type: str,
              fields: Mapping[str, str]) -> tuple:
    """``(body, content_type_header)`` of a one-file multipart upload."""
    boundary = uuid.uuid4().hex
    safe_name = filename
    for bad in ("\\", '"', "\r", "\n"):
        safe_name = safe_name.replace(bad, "_")
    safe_type = content_type.replace("\r", "").replace("\n", "")
    chunks = []
    for name, value in fields.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    chunks.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
            f"Content-Type: {safe_type}\r\n\r\n"
        ).encode()
    )
    chunks.append(data)
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def setting(name: str, default):
    """A core setting when Django is configured, else *default*."""
    from django.conf import settings as django_settings

    if not django_settings.configured:
        return default
    from .conf import integrations_settings

    return getattr(integrations_settings, name)


def _retry_after(headers: Mapping[str, str]) -> Optional[float]:
    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except ValueError:
        return None


# ── client ───────────────────────────────────────────────────────────


class ApiClient:
    """Requests against one host. Subclasses supply the authentication.

    ``secrets`` are strings that must never appear in an error text.
    """

    user_agent = "stapel-integrations"

    def __init__(self, host: str, *, headers: Optional[Mapping[str, str]] = None,
                 secrets=(), transport=None, timeout: Optional[float] = None,
                 max_retries: Optional[int] = None, sleep=time.sleep) -> None:
        self.host = host
        self._headers = dict(headers or {})
        self._secrets = tuple(s for s in secrets if s)
        if transport is None:
            transport = setting("INTEGRATIONS_TRANSPORT", SafeHttpsTransport)
        self.transport = transport() if isinstance(transport, type) else transport
        self.timeout = float(
            timeout if timeout is not None else setting("INTEGRATIONS_TIMEOUT_SECONDS", 20.0))
        self.max_retries = int(
            max_retries if max_retries is not None else setting("INTEGRATIONS_MAX_RETRIES", 2))
        self.max_response_bytes = int(
            setting("INTEGRATIONS_MAX_RESPONSE_BYTES", 10 * 1024 * 1024))
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.host}>"

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[hidden]")
        return " ".join(text.split())[:_DETAIL_LIMIT]

    # ── per-service hooks ────────────────────────────────────────────

    def error_detail(self, body: bytes) -> str:
        """The service's refusal in one line."""
        return body.decode("utf-8", "replace").strip()

    def build_error(self, status: int, headers: Mapping[str, str], detail: str,
                    read_only: bool) -> IntegrationError:
        retry_after = _retry_after(headers)
        if status == 429:
            kind: type = RateLimited
        elif status >= 500:
            kind = Unavailable if read_only else UnknownOutcome
        elif 300 <= status < 400:
            return ConfigError("the service answered with a redirect", status=status)
        else:
            kind = {401: AuthError, 403: PermissionDeniedError,
                    404: NotFoundError}.get(status, RejectedError)
        return kind(detail, status=status, retry_after=retry_after)

    # ── requests ─────────────────────────────────────────────────────

    def get(self, path: str, params: Optional[Mapping] = None, **kwargs):
        return self.request("GET", path, params=params, **kwargs)

    def post(self, path: str, json: Any = None, **kwargs):
        return self.request("POST", path, json=json, **kwargs)

    def put(self, path: str, json: Any = None, **kwargs):
        return self.request("PUT", path, json=json, **kwargs)

    def patch(self, path: str, json: Any = None, **kwargs):
        return self.request("PATCH", path, json=json, **kwargs)

    def delete(self, path: str, params: Optional[Mapping] = None, **kwargs):
        return self.request("DELETE", path, params=params, **kwargs)

    def upload(self, method: str, path: str, filename: str, data: bytes,
               content_type: str = "application/octet-stream",
               fields: Optional[Mapping[str, str]] = None,
               headers: Optional[Mapping[str, str]] = None):
        body, header = multipart(filename, data, content_type, fields or {})
        return self.request(
            method, path, body=body, headers={"Content-Type": header, **(headers or {})})

    def request(self, method: str, path: str, *, params: Optional[Mapping] = None,
                json: Any = None, body: Optional[bytes] = None,
                headers: Optional[Mapping[str, str]] = None, read_only: Optional[bool] = None,
                raw: bool = False, max_response_bytes: Optional[int] = None):
        """Decoded JSON (``None`` for an empty answer), or bytes with ``raw``.

        ``read_only`` marks a POST that changes nothing (a search), which
        makes it retryable like a GET.
        """
        if not path.startswith("/") or path.startswith("//"):
            raise RejectedError("a request path starts with a single slash")
        method = method.upper()
        if read_only is None:
            read_only = method in _SAFE_METHODS
        target = path
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                target += ("&" if "?" in target else "?") + urlencode(clean, doseq=True)
        all_headers = {
            "Host": self.host,
            "Accept": "*/*" if raw else "application/json",
            "User-Agent": self.user_agent,
            **self._headers,
        }
        if json is not None:
            body = jsonlib.dumps(json).encode("utf-8")
            all_headers["Content-Type"] = "application/json"
        all_headers.update(headers or {})

        attempt = 0
        give_up = time.monotonic() + float(setting("INTEGRATIONS_DEADLINE_SECONDS", 60))

        def may_retry(delay: float) -> bool:
            return (read_only and attempt < self.max_retries
                    and time.monotonic() + delay < give_up)

        while True:
            try:
                response = self.transport.send(
                    method, self.host, target, all_headers, body,
                    timeout=self.timeout,
                    max_response_bytes=max_response_bytes or self.max_response_bytes,
                )
            except TransportFailure as exc:
                if may_retry(attempt + 1):
                    attempt += 1
                    self._sleep(attempt)
                    continue
                if not read_only and exc.sent:
                    raise UnknownOutcome(self.redact(str(exc))) from exc
                raise Unavailable(self.redact(str(exc))) from exc

            status = response.status
            if 200 <= status < 300:
                if raw:
                    return response.body
                return self.decode(response, read_only)

            retry_after = _retry_after(response.headers)
            if status == 429 or status >= 500:
                delay = retry_after if retry_after is not None else attempt + 1
                if (may_retry(delay)
                        and delay <= float(setting("INTEGRATIONS_MAX_RETRY_AFTER_SECONDS", 30))):
                    attempt += 1
                    self._sleep(delay)
                    continue
            raise self.build_error(
                status, response.headers, self.redact(self.error_detail(response.body)), read_only)

    def decode(self, response: RawResponse, read_only: bool):
        if not response.body.strip():
            return None
        try:
            return jsonlib.loads(response.body.decode("utf-8"))
        except ValueError as exc:
            kind = Unavailable if read_only else UnknownOutcome
            raise kind("the answer is not JSON", status=response.status) from exc


__all__ = [
    "ApiClient", "AuthError", "ConfigError", "IntegrationError", "NotFoundError",
    "PermissionDeniedError", "RateLimited", "RawResponse", "RejectedError",
    "SafeHttpsTransport", "TransportFailure", "Unavailable", "UnknownOutcome",
    "host_allowed", "multipart", "parse_https_url", "path_segment", "setting",
]

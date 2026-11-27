"""Regressions from the security review of 0.1.0."""
import socket
import time
import uuid

import pytest

from stapel_integrations_core import services
from stapel_integrations_core import stpl_integrations_net as net
from stapel_integrations_core.actions import handle_user_merged
from stapel_integrations_core.models import IntegrationConnection
from stapel_integrations_core.stpl_integrations_markdown import escape, parse, parse_inline
from stapel_integrations_core.stpl_integrations_providers import (
    CheckResult, Field, IntegrationProvider, register_provider,
)
from stapel_integrations_core.stpl_integrations_testing import FakeTransport

DURING: dict = {}


class RaceProvider(IntegrationProvider):
    slug = "race"
    title = "Race"
    fields = (
        Field("url", rebinds=True), Field("seen", read_only=True),
        Field("token", "secret", required=True), Field("extra", "secret"),
    )

    def clean(self, config, secrets):
        hook = DURING.pop("clean", None)
        if hook:
            hook()
        return config, secrets

    def check(self, config, secrets):
        hook = DURING.pop("check", None)
        if hook:
            hook()
        return CheckResult(True, {"race": ""}, {"seen": config.get("url", "")})


register_provider(RaceProvider())


@pytest.fixture
def owner(db):
    from django.contrib.auth import get_user_model

    DURING.clear()
    return get_user_model().objects.create(username="o", email="o@example.com")


def make(owner, name="n", **config):
    return services.create_connection(
        owner, "user", str(owner.pk), provider="race", name=name,
        config={"url": "old", **config}, secrets={"token": "OLD", "extra": "KEEP"})


def test_check_never_writes_back_a_stale_binding(owner):
    row = make(owner)
    DURING["check"] = lambda: services.update_connection(
        owner, row.id, config={"url": "new"}, secrets={"token": "NEW"})
    services.check_connection(owner, row.id)
    row.refresh_from_db()
    assert row.config == {"url": "new"} and services.read_secrets(row) == {"token": "NEW"}
    assert row.last_check_ok is None


def test_check_of_a_deleted_connection_is_not_found(owner):
    row = make(owner)
    DURING["check"] = lambda: services.delete_connection(owner, row.id)
    with pytest.raises(services.ConnectionNotFound):
        services.check_connection(owner, row.id)
    assert not IntegrationConnection.objects.exists()


def test_update_does_not_undo_a_concurrent_access_change(owner):
    row = make(owner)
    DURING["clean"] = lambda: services.set_use_level(owner, row.id, "owner")
    services.update_connection(owner, row.id, name="renamed")
    row.refresh_from_db()
    assert (row.name, row.use_level) == ("renamed", "owner")


def test_update_does_not_resurrect_an_erased_credential(owner):
    """A save of a vanished row must not fall back to INSERT.

    The simulated erasure shares the update's transaction, so what proves the
    property is the SQL: no INSERT is ever issued.
    """
    from django.db import connection as db
    from django.test.utils import CaptureQueriesContext

    row = make(owner)
    DURING["clean"] = lambda: IntegrationConnection.objects.all().delete()
    with CaptureQueriesContext(db) as queries:
        with pytest.raises(services.ConnectionNotFound):
            services.update_connection(owner, row.id, name="renamed")
    assert not [q for q in queries if q["sql"].startswith("INSERT")]


def test_optional_secret_does_not_survive_a_move(owner):
    row = make(owner)
    services.update_connection(owner, row.id, config={"url": "elsewhere"}, secrets={"token": "T2"})
    row.refresh_from_db()
    assert services.read_secrets(row) == {"token": "T2"}


def test_merge_accepts_any_uuid_spelling_and_repeated_name_collisions(owner):
    row = make(owner, name="Team")
    old, new = str(owner.pk), str(uuid.uuid4())
    for name in ("Team", f"Team ({str(row.id)[:8]})"):
        IntegrationConnection.objects.create(
            provider="race", scope_type="user", scope_id=new, name=name, secrets_encrypted="x")

    class Event:
        payload = {"from_user_id": old.upper(), "into_user_id": new.upper()}

    handle_user_merged(Event())
    row.refresh_from_db()
    assert row.scope_id == new


def test_unknown_field_name_is_not_echoed(owner):
    with pytest.raises(services.InvalidValue) as caught:
        services.create_connection(owner, "user", str(owner.pk), provider="race", name="n",
                                   config={"a\ud800<x>": "1"}, secrets={"token": "t"})
    assert caught.value.field == "config"


@pytest.mark.parametrize("url", [
    "https://a..example.com", "https://" + "a" * 70 + ".example.com", "https://é.example.com",
    "https://a%41.example.com",
])
def test_malformed_host_labels_are_refused(url):
    with pytest.raises(net.ConfigError):
        net.parse_https_url(url, [".example.com"])


def test_unencodable_host_is_a_transport_failure(monkeypatch):
    def boom(*a, **k):
        raise UnicodeError("label too long")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    with pytest.raises(net.TransportFailure):
        net.SafeHttpsTransport().send("GET", "x", "/", {}, None, timeout=1, max_response_bytes=1)


@pytest.mark.parametrize("hostile", [
    ">" * 1500, "".join("  " * i + "- x\n" for i in range(700)),
    "[" * 64000, "|a\n" + "-" * 64000 + "x", "**a " * 16000, "*a " * 21000, "~~a " * 16000,
    "```" + " " * 64000 + "`", "[a](" * 16000,
])
def test_hostile_markdown_is_parsed_quickly_without_recursion_errors(hostile):
    started = time.monotonic()
    parse(hostile)
    assert time.monotonic() - started < 2.0


def test_oversized_markdown_is_refused():
    with pytest.raises(net.RejectedError):
        parse("a" * 600_001)


def hrefs(nodes):
    return [m[1] for n in nodes if n[0] == "text" for m in n[2] if isinstance(m, tuple)]


@pytest.mark.parametrize("label", [
    "https://bank.example.com/login", "bank.example.com", "www.bank.example.com/x",
])
def test_a_label_that_names_another_site_shows_the_real_address(label):
    nodes = parse_inline(f"[{label}](https://evil.example/x)")
    assert [n[1] for n in nodes] == ["https://evil.example/x"] and hrefs(nodes) == ["https://evil.example/x"]


def test_honest_labels_survive():
    assert parse_inline("[the notes](https://a.example/n)")[0][1] == "the notes"
    assert parse_inline("[a.example/n](https://a.example/n)")[0][1] == "a.example/n"


@pytest.mark.parametrize("url", ["https://a.example.com/my_page", "https://a.example.com/a-b.c#d_e"])
def test_escape_leaves_bare_urls_alone(url):
    nodes = parse_inline(escape(f"see {url} now_then"))
    assert hrefs(nodes) == [url] and "".join(n[1] for n in nodes) == f"see {url} now_then"


class Clock(FakeTransport):
    """Every attempt costs 40 seconds."""

    def __init__(self, now):
        super().__init__()
        self.now = now

    def send(self, *args, **kwargs):
        self.now[0] += 40
        return super().send(*args, **kwargs)


def test_retries_stop_at_the_overall_deadline(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(net.time, "monotonic", lambda: now[0])
    transport = Clock(now)
    transport.on("GET", "/r", (503, {}))
    with pytest.raises(net.Unavailable):
        net.ApiClient("a.example.com", transport=transport, sleep=lambda _s: None, max_retries=5).get("/r")
    assert len(transport.calls) == 2


def test_outbound_actions_are_throttled(owner, api_client):
    from django.core.cache import cache
    from django.test import override_settings

    cache.clear()
    row = make(owner)
    api_client.force_authenticate(owner)
    with override_settings(STAPEL_INTEGRATIONS_CORE={"INTEGRATIONS_THROTTLE_RATE": "3/min"}):
        codes = [api_client.post(f"/integrations/api/v1/connections/{row.id}/check").status_code
                 for _ in range(5)]
    assert codes[-1] == 429, codes


@pytest.mark.parametrize("prelude,drip", [
    (b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n", b"a"),
    (b"", b"HTTP/1.1 100 Continue\r\n\r\n"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n", b"a"),
])
def test_a_dripping_server_cannot_hold_the_caller(monkeypatch, prelude, drip):
    """The real transport against a real socket; only TLS and DNS are replaced."""
    import ssl
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    stop = threading.Event()

    def serve():
        peer, _ = server.accept()
        peer.recv(4096)
        try:
            peer.sendall(prelude)
            while not stop.wait(0.1):
                peer.sendall(drip)
        except OSError:
            pass
        finally:
            peer.close()

    threading.Thread(target=serve, daemon=True).start()
    real_connect = socket.create_connection
    monkeypatch.setattr(net.SafeHttpsTransport, "_resolve", lambda self, host: "127.0.0.1")
    monkeypatch.setattr(net.socket, "create_connection",
                        lambda address, timeout=None: real_connect(server.getsockname(), timeout=timeout))
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", lambda self, sock, server_hostname=None: sock)
    started = time.monotonic()
    try:
        with pytest.raises(net.TransportFailure) as caught:
            net.SafeHttpsTransport().send("GET", "a.example.com", "/", {}, None,
                                          timeout=0.4, max_response_bytes=10_000)
    finally:
        stop.set()
        server.close()
    assert caught.value.sent and time.monotonic() - started < 3.0

import socket

import pytest

from stapel_integrations_core import stpl_integrations_net as net
from stapel_integrations_core.stpl_integrations_testing import FakeTransport


def client(transport, **kwargs):
    return net.ApiClient("api.example.com", transport=transport, sleep=lambda _s: None, **kwargs)


@pytest.mark.parametrize("url", [
    "http://a.example.com", "https://a.example.com:8443", "https://u:p@a.example.com",
    "https://a.example.com.evil.test", "https://evilexample.com", "https://.example.com",
    "https://127.0.0.1", "https://[::1]", "https://a.example.com@evil.test",
    "https://a.example.com:abc", "https://a.example.com/x y", "https://a.example.com\\@evil.test",
    "",
])
def test_url_refused(url):
    with pytest.raises(net.ConfigError):
        net.parse_https_url(url, [".example.com"])


def test_url_accepted_and_refusal_never_repeats_it():
    assert net.parse_https_url("https://A.Example.com:443/x", [".example.com"]).hostname == "a.example.com"
    with pytest.raises(net.ConfigError) as caught:
        net.parse_https_url("https://evil.test/SECRET-PATH", [".example.com"])
    assert "SECRET" not in str(caught.value)


def test_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("10.0.0.5", 443)),
    ])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("dialled"))
    with pytest.raises(net.ConfigError):
        net.SafeHttpsTransport().send("GET", "a.example.com", "/", {}, None,
                                      timeout=1, max_response_bytes=10)


def test_read_is_retried_and_write_is_not():
    transport = FakeTransport()
    transport.on("GET", "/r", (503, {}), {"ok": 1})
    transport.on("POST", "/w", (503, {}), {"ok": 1})
    api = client(transport)
    assert api.get("/r") == {"ok": 1}
    with pytest.raises(net.UnknownOutcome):
        api.post("/w", {})
    assert [x["path"] for x in transport.calls] == ["/r", "/r", "/w"]


@pytest.mark.parametrize("sent,kind", [(True, net.UnknownOutcome), (False, net.Unavailable)])
def test_broken_write_says_whether_it_may_have_happened(sent, kind):
    transport = FakeTransport()
    transport.on("POST", "/w", net.TransportFailure("boom", sent=sent))
    with pytest.raises(kind):
        client(transport).post("/w", {})
    assert len(transport.calls) == 1


@pytest.mark.parametrize("status,kind", [
    (401, net.AuthError), (403, net.PermissionDeniedError), (404, net.NotFoundError),
    (400, net.RejectedError), (429, net.RateLimited), (302, net.ConfigError),
])
def test_status_to_error_and_secrets_are_redacted(status, kind):
    transport = FakeTransport()
    transport.on("POST", "/w", (status, "denied for tok-SECRET-123"))
    with pytest.raises(kind) as caught:
        client(transport, secrets=["tok-SECRET-123"]).post("/w", {})
    assert "SECRET" not in str(caught.value) + caught.value.detail


@pytest.mark.parametrize("path", ["//evil.test/x", "https://evil.test/x", "rest"])
def test_request_path_cannot_leave_the_host(path):
    with pytest.raises(net.RejectedError):
        client(FakeTransport()).get(path)


@pytest.mark.parametrize("value", ["..", ".", "  "])
def test_dot_segments_refused(value):
    with pytest.raises(net.RejectedError):
        net.path_segment(value)


def test_segment_quotes_slashes():
    assert net.path_segment("../../admin") == "..%2F..%2Fadmin"


def test_multipart_filename_cannot_inject_headers():
    transport = FakeTransport()
    transport.on("POST", "/up", {})
    client(transport).upload("POST", "/up", 'a"\r\nX-Evil: 1.txt', b"data")
    assert b"\r\nX-Evil" not in transport.calls[0]["body"]

"""Test support for integration packages and hosts: a scripted transport."""
import json
from urllib.parse import parse_qs, urlsplit

from .stpl_integrations_net import RawResponse


class FakeTransport:
    """Records requests and answers them from a route table."""

    def __init__(self):
        self.routes = {}
        self.calls = []

    def on(self, method, path, *answers):
        """Each answer: ``(status, body)``, ``body``, or an exception. The last repeats."""
        self.routes[(method, path)] = list(answers)

    def send(self, method, host, target, headers, body, *, timeout, max_response_bytes):
        parts = urlsplit(target)
        is_json = headers.get("Content-Type", "").startswith("application/json")
        self.calls.append({
            "method": method, "host": host, "path": parts.path,
            "query": {k: v[0] for k, v in parse_qs(parts.query).items()},
            "query_all": parse_qs(parts.query),
            "headers": dict(headers), "body": body,
            "json": json.loads(body) if body and is_json else None,
        })
        queue = self.routes.get((method, parts.path))
        assert queue, f"unscripted request {method} {parts.path}"
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        status, payload = answer if isinstance(answer, tuple) else (200, answer)
        if isinstance(payload, bytes):
            return RawResponse(status, {}, payload)
        if isinstance(payload, str):
            return RawResponse(status, {}, payload.encode())
        return RawResponse(status, {}, b"" if payload is None else json.dumps(payload).encode())

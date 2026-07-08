import urllib.error

from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.web.commands import WebFetchCommand
from xcode_agent.web.fetch_client import FetchClient, FetchResponse


class StaticTransport:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = 0

    def fetch(self, url, *, timeout_seconds, max_bytes, policy):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


def _runtime_with_transport(transport):
    registry = CommandRegistry()
    registry.register(WebFetchCommand(client=FetchClient(transport=transport)))
    return SessionRuntime(registry)


def test_web_fetch_extracts_html_and_chunks(tmp_path):
    transport = StaticTransport(
        FetchResponse(
            url="https://example.com",
            final_url="https://example.com",
            content_type="text/html; charset=utf-8",
            body=(
                b"<html><head><title>Hello</title></head><body><nav>skip</nav>"
                b"<h1>Title</h1><p>Body text</p></body></html>"
            ),
        )
    )

    result = _runtime_with_transport(transport).run(
        "web.fetch",
        {"url": "https://example.com"},
        workspace=tmp_path,
    )

    assert result.ok is True
    assert result.content["title"] == "Hello"
    assert "Body text" in result.content["text"]
    assert "skip" not in result.content["text"]
    assert result.content["chunks"]


def test_web_fetch_reports_http_timeout_and_unsupported_content_type(tmp_path):
    timeout_result = _runtime_with_transport(StaticTransport(error=TimeoutError())).run(
        "web.fetch",
        {"url": "https://example.com"},
        workspace=tmp_path,
    )

    assert timeout_result.ok is False
    assert timeout_result.metadata["error_code"] == "web.fetch.timeout"

    unsupported = _runtime_with_transport(
        StaticTransport(
            FetchResponse(
                url="https://example.com/file",
                final_url="https://example.com/file",
                content_type="application/octet-stream",
                body=b"binary",
            )
        )
    ).run("web.fetch", {"url": "https://example.com/file"}, workspace=tmp_path)

    assert unsupported.ok is False
    assert unsupported.metadata["error_code"] == "web.fetch.unsupported_content_type"


def test_web_fetch_reports_404(tmp_path):
    error = urllib.error.HTTPError("https://example.com", 404, "not found", {}, None)

    result = _runtime_with_transport(StaticTransport(error=error)).run(
        "web.fetch",
        {"url": "https://example.com"},
        workspace=tmp_path,
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "web.fetch.http_error"


def test_web_fetch_revalidates_redirect_final_url(tmp_path):
    transport = StaticTransport(
        FetchResponse(
            url="https://example.com",
            final_url="http://127.0.0.1/private",
            content_type="text/plain",
            body=b"private",
        )
    )

    result = _runtime_with_transport(transport).run(
        "web.fetch",
        {"url": "https://example.com"},
        workspace=tmp_path,
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "web.fetch.private_network_denied"


def test_web_fetch_cache_hit(tmp_path):
    transport = StaticTransport(
        FetchResponse(
            url="https://example.com",
            final_url="https://example.com",
            content_type="text/plain",
            body=b"cached text",
        )
    )
    runtime = _runtime_with_transport(transport)

    first = runtime.run("web.fetch", {"url": "https://example.com"}, workspace=tmp_path)
    second = runtime.run("web.fetch", {"url": "https://example.com"}, workspace=tmp_path)

    assert first.ok is True
    assert second.ok is True
    assert second.content["from_cache"] is True
    assert transport.calls == 1

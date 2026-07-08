import urllib.error

from xcode_agent.commands.base import CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.web.commands import WebSearchCommand
from xcode_agent.web.errors import WebError
from xcode_agent.web.schemas import SearchResult
from xcode_agent.web.search_client import (
    BraveSearchProvider,
    FakeSearchProvider,
    MCPSearchProvider,
    TavilySearchProvider,
    provider_from_env,
    provider_from_settings,
)


def test_fake_provider_search_runs_through_session_runtime(tmp_path):
    registry = CommandRegistry()
    registry.register(
        WebSearchCommand(
            provider=FakeSearchProvider(
                [
                    SearchResult.create(
                        title="Docs",
                        url="https://docs.example.com/page",
                        snippet="Example docs",
                        source="docs.example.com",
                        rank=1,
                    )
                ]
            )
        )
    )
    sink = TestEventSink()

    result = SessionRuntime(registry, event_bus=EventBus([sink])).run(
        "web.search",
        {"query": "docs", "max_results": 5},
        workspace=tmp_path,
    )

    assert result.ok is True
    assert result.content["results"][0]["title"] == "Docs"
    assert result.metadata["provider"] == "fake"
    assert "web.search.started" in sink.event_types()
    assert "web.search.completed" in sink.event_types()


def test_brave_provider_normalizes_results_with_fake_transport():
    def transport(url, headers, timeout_seconds):
        assert headers["X-Subscription-Token"] == "test-key"
        return {
            "web": {
                "results": [
                    {
                        "title": "Result",
                        "url": "https://example.com/a",
                        "description": "Snippet",
                        "age": "2026-06-27",
                    }
                ]
            }
        }

    provider = BraveSearchProvider(api_key="test-key", transport=transport)

    results = provider.search(query="hello", max_results=10)

    assert len(results) == 1
    assert results[0].url == "https://example.com/a"
    assert results[0].snippet == "Snippet"


def test_brave_provider_reports_missing_key():
    provider = BraveSearchProvider(env={})

    try:
        provider.search(query="hello", max_results=1)
    except WebError as exc:
        assert exc.error_code == "web.search.provider_unconfigured"
    else:
        raise AssertionError("expected provider_unconfigured")


def test_brave_provider_reports_rate_limit():
    def transport(url, headers, timeout_seconds):
        raise urllib.error.HTTPError(url, 429, "rate limited", {}, None)

    provider = BraveSearchProvider(api_key="test-key", transport=transport)

    try:
        provider.search(query="hello", max_results=1)
    except WebError as exc:
        assert exc.error_code == "web.search.rate_limited"
    else:
        raise AssertionError("expected rate limit")


def test_tavily_provider_normalizes_results_with_fake_transport():
    def transport(url, headers, payload, timeout_seconds):
        assert url == "https://api.tavily.com/search"
        assert headers["Authorization"] == "Bearer tvly-test"
        assert headers["Content-Type"] == "application/json"
        assert payload["query"] == "hello"
        assert payload["max_results"] == 10
        assert payload["search_depth"] == "basic"
        assert payload["include_domains"] == ["docs.example.com"]
        assert payload["exclude_domains"] == ["spam.example.com"]
        assert payload["time_range"] == "week"
        return {
            "results": [
                {
                    "title": "Tavily Result",
                    "url": "https://docs.example.com/a",
                    "content": "Tavily snippet",
                    "published_date": "2026-06-29",
                }
            ]
        }

    provider = TavilySearchProvider(api_key="tvly-test", transport=transport)

    results = provider.search(
        query="hello",
        max_results=10,
        allowed_domains=["docs.example.com"],
        blocked_domains=["spam.example.com"],
        recency_days=7,
    )

    assert len(results) == 1
    assert results[0].title == "Tavily Result"
    assert results[0].url == "https://docs.example.com/a"
    assert results[0].snippet == "Tavily snippet"
    assert results[0].published_at == "2026-06-29"


def test_tavily_provider_reports_missing_key():
    provider = TavilySearchProvider(env={})

    try:
        provider.search(query="hello", max_results=1)
    except WebError as exc:
        assert exc.error_code == "web.search.provider_unconfigured"
    else:
        raise AssertionError("expected provider_unconfigured")


def test_tavily_provider_reports_rate_limit_and_quota():
    def rate_limited_transport(url, headers, payload, timeout_seconds):
        raise urllib.error.HTTPError(url, 429, "rate limited", {}, None)

    provider = TavilySearchProvider(api_key="tvly-test", transport=rate_limited_transport)

    try:
        provider.search(query="hello", max_results=1)
    except WebError as exc:
        assert exc.error_code == "web.search.rate_limited"
    else:
        raise AssertionError("expected rate limit")

    def quota_transport(url, headers, payload, timeout_seconds):
        raise urllib.error.HTTPError(url, 432, "quota exceeded", {}, None)

    provider = TavilySearchProvider(api_key="tvly-test", transport=quota_transport)

    try:
        provider.search(query="hello", max_results=1)
    except WebError as exc:
        assert exc.error_code == "web.search.quota_exceeded"
    else:
        raise AssertionError("expected quota exceeded")


def test_provider_from_env_supports_tavily():
    provider = provider_from_env(
        {"XCODE_AGENT_WEB_SEARCH_PROVIDER": "tavily", "TAVILY_API_KEY": "tvly-test"}
    )

    assert isinstance(provider, TavilySearchProvider)


def test_tavily_provider_supports_custom_api_key_env():
    def transport(url, headers, payload, timeout_seconds):
        assert headers["Authorization"] == "Bearer tvly-custom"
        return {"results": []}

    provider = TavilySearchProvider(
        api_key_env="CUSTOM_TAVILY_KEY",
        env={"CUSTOM_TAVILY_KEY": "tvly-custom"},
        transport=transport,
    )

    results = provider.search(query="hello", max_results=1)

    assert results == []


def test_tavily_provider_can_fallback_to_user_environment():
    def transport(url, headers, payload, timeout_seconds):
        assert headers["Authorization"] == "Bearer tvly-user"
        return {"results": []}

    provider = TavilySearchProvider(
        api_key_env="CUSTOM_TAVILY_KEY",
        env={},
        transport=transport,
        allow_user_env_fallback=True,
        user_env_reader=lambda key_name: "tvly-user"
        if key_name == "CUSTOM_TAVILY_KEY"
        else None,
    )

    results = provider.search(query="hello", max_results=1)

    assert results == []


def test_provider_from_settings_supports_tavily_custom_api_key_env():
    provider = provider_from_settings(
        "tavily",
        env={"CUSTOM_TAVILY_KEY": "tvly-custom"},
        api_key_env="CUSTOM_TAVILY_KEY",
    )

    assert isinstance(provider, TavilySearchProvider)
    assert provider.api_key_env == "CUSTOM_TAVILY_KEY"


def test_provider_from_settings_can_enable_user_environment_fallback():
    provider = provider_from_settings(
        "tavily",
        env={},
        api_key_env="CUSTOM_TAVILY_KEY",
        allow_user_env_fallback=True,
    )

    assert isinstance(provider, TavilySearchProvider)
    assert provider.allow_user_env_fallback is True


def test_web_search_command_uses_workspace_web_search_config(tmp_path):
    config_dir = tmp_path / ".xcode-agent"
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        """
[web.search]
provider = "fake"
""".strip(),
        encoding="utf-8",
    )
    registry = CommandRegistry()
    registry.register(WebSearchCommand())

    result = SessionRuntime(registry, env={}).run(
        "web.search",
        {"query": "docs", "max_results": 5},
        workspace=tmp_path,
    )

    assert result.ok is True
    assert result.metadata["provider"] == "fake"


def test_mcp_provider_normalizes_results_and_reports_unconfigured():
    class Adapter:
        def invoke(self, payload):
            return CommandResult(
                ok=True,
                content={
                    "results": [
                        {"title": "MCP", "url": "https://example.com", "snippet": "S"}
                    ]
                },
            )

    results = MCPSearchProvider(Adapter()).search(query="mcp", max_results=5)

    assert results[0].title == "MCP"

    try:
        MCPSearchProvider().search(query="mcp", max_results=5)
    except WebError as exc:
        assert exc.error_code == "web.search.provider_unconfigured"
    else:
        raise AssertionError("expected provider_unconfigured")

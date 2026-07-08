from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlsplit

from xcode_agent.commands.base import CommandResult
from xcode_agent.web.config import default_api_key_env
from xcode_agent.web.errors import WebError
from xcode_agent.web.schemas import SearchResult, utc_now_iso


class SearchProvider(Protocol):
    name: str

    def search(
        self,
        *,
        query: str,
        max_results: int,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        raise NotImplementedError


BraveTransport = Callable[[str, dict[str, str], float], dict[str, Any]]
TavilyTransport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]
UserEnvReader = Callable[[str], str | None]


class BraveSearchProvider:
    name = "brave"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_key_env: str = "BRAVE_SEARCH_API_KEY",
        env: dict[str, str] | None = None,
        transport: BraveTransport | None = None,
        timeout_seconds: float = 20,
        allow_user_env_fallback: bool = False,
        user_env_reader: UserEnvReader | None = None,
    ) -> None:
        self.env = env if env is not None else os.environ
        self.api_key = api_key
        self.api_key_env = api_key_env
        self.transport = transport or _urlopen_json
        self.timeout_seconds = timeout_seconds
        self.allow_user_env_fallback = allow_user_env_fallback
        self.user_env_reader = user_env_reader or _read_windows_user_env

    def search(
        self,
        *,
        query: str,
        max_results: int,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        api_key = self.api_key or _resolve_api_key(
            self.env,
            self.api_key_env,
            allow_user_env_fallback=self.allow_user_env_fallback,
            user_env_reader=self.user_env_reader,
        )
        if not api_key:
            raise WebError(
                f"{self.api_key_env} is not configured.",
                error_code="web.search.provider_unconfigured",
            )
        search_query = _query_with_filters(
            query,
            allowed_domains=allowed_domains or [],
            blocked_domains=blocked_domains or [],
        )
        params = {"q": search_query, "count": str(max_results)}
        if recency_days is not None and recency_days <= 1:
            params["freshness"] = "pd"
        elif recency_days is not None and recency_days <= 7:
            params["freshness"] = "pw"
        elif recency_days is not None and recency_days <= 31:
            params["freshness"] = "pm"
        url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(params)
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "X-Subscription-Token": api_key,
            "User-Agent": "xcode-agent-web-search/1.0",
        }
        try:
            data = self.transport(url, headers, self.timeout_seconds)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise WebError(
                    "Brave Search rate limited.",
                    error_code="web.search.rate_limited",
                ) from exc
            raise WebError(
                f"Brave Search HTTP error: {exc.code}",
                error_code="web.search.provider_unavailable",
            ) from exc
        except urllib.error.URLError as exc:
            raise WebError(
                f"Brave Search unavailable: {exc.reason}",
                error_code="web.search.provider_unavailable",
            ) from exc

        raw_results = (
            ((data.get("web") or {}).get("results") or []) if isinstance(data, dict) else []
        )
        retrieved_at = utc_now_iso()
        results: list[SearchResult] = []
        for index, item in enumerate(raw_results[:max_results], start=1):
            if not isinstance(item, dict):
                continue
            url_value = str(item.get("url") or "")
            if not url_value:
                continue
            results.append(
                SearchResult.create(
                    title=str(item.get("title") or ""),
                    url=url_value,
                    snippet=str(item.get("description") or item.get("snippet") or ""),
                    source=_source_from_url(url_value),
                    published_at=str(item.get("age") or item.get("page_age") or ""),
                    rank=index,
                    retrieved_at=retrieved_at,
                )
            )
        return results


class TavilySearchProvider:
    name = "tavily"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_key_env: str = "TAVILY_API_KEY",
        env: dict[str, str] | None = None,
        transport: TavilyTransport | None = None,
        timeout_seconds: float = 20,
        allow_user_env_fallback: bool = False,
        user_env_reader: UserEnvReader | None = None,
    ) -> None:
        self.env = env if env is not None else os.environ
        self.api_key = api_key
        self.api_key_env = api_key_env
        self.transport = transport or _urlopen_json_post
        self.timeout_seconds = timeout_seconds
        self.allow_user_env_fallback = allow_user_env_fallback
        self.user_env_reader = user_env_reader or _read_windows_user_env

    def search(
        self,
        *,
        query: str,
        max_results: int,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        api_key = self.api_key or _resolve_api_key(
            self.env,
            self.api_key_env,
            allow_user_env_fallback=self.allow_user_env_fallback,
            user_env_reader=self.user_env_reader,
        )
        if not api_key:
            raise WebError(
                f"{self.api_key_env} is not configured.",
                error_code="web.search.provider_unconfigured",
            )
        payload: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
            "include_favicon": False,
        }
        if allowed_domains:
            payload["include_domains"] = allowed_domains
        if blocked_domains:
            payload["exclude_domains"] = blocked_domains
        time_range = _tavily_time_range(recency_days)
        if time_range:
            payload["time_range"] = time_range
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "xcode-agent-web-search/1.0",
        }
        try:
            data = self.transport(
                "https://api.tavily.com/search",
                headers,
                payload,
                self.timeout_seconds,
            )
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise WebError(
                    "Tavily API key is invalid or missing.",
                    error_code="web.search.provider_unconfigured",
                ) from exc
            if exc.code == 429:
                raise WebError(
                    "Tavily Search rate limited.",
                    error_code="web.search.rate_limited",
                ) from exc
            if exc.code in {432, 433}:
                raise WebError(
                    "Tavily Search quota exceeded.",
                    error_code="web.search.quota_exceeded",
                ) from exc
            raise WebError(
                f"Tavily Search HTTP error: {exc.code}",
                error_code="web.search.provider_unavailable",
            ) from exc
        except urllib.error.URLError as exc:
            raise WebError(
                f"Tavily Search unavailable: {exc.reason}",
                error_code="web.search.provider_unavailable",
            ) from exc

        raw_results = data.get("results", []) if isinstance(data, dict) else []
        retrieved_at = utc_now_iso()
        results: list[SearchResult] = []
        for index, item in enumerate(raw_results[:max_results], start=1):
            if not isinstance(item, dict):
                continue
            url_value = str(item.get("url") or "")
            if not url_value:
                continue
            results.append(
                SearchResult.create(
                    title=str(item.get("title") or ""),
                    url=url_value,
                    snippet=str(
                        item.get("content")
                        or item.get("snippet")
                        or item.get("description")
                        or ""
                    ),
                    source=_source_from_url(url_value),
                    published_at=str(
                        item.get("published_date")
                        or item.get("published_at")
                        or item.get("date")
                        or ""
                    ),
                    rank=index,
                    retrieved_at=retrieved_at,
                )
            )
        return results


class FakeSearchProvider:
    name = "fake"

    def __init__(self, results: list[SearchResult] | None = None) -> None:
        self.results = results or []

    def search(
        self,
        *,
        query: str,
        max_results: int,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        return self.results[:max_results]


class MCPAdapterLike(Protocol):
    def invoke(self, payload: dict[str, Any]) -> CommandResult:
        raise NotImplementedError


class MCPSearchProvider:
    name = "mcp"

    def __init__(self, adapter: MCPAdapterLike | None = None) -> None:
        self.adapter = adapter

    def search(
        self,
        *,
        query: str,
        max_results: int,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        if self.adapter is None:
            raise WebError(
                "MCP search adapter is not configured.",
                error_code="web.search.provider_unconfigured",
            )
        result = self.adapter.invoke(
            {
                "query": query,
                "max_results": max_results,
                "allowed_domains": allowed_domains or [],
                "blocked_domains": blocked_domains or [],
                "recency_days": recency_days,
            }
        )
        if not result.ok:
            error_code = str(result.metadata.get("error_code", "web.search.provider_unavailable"))
            raise WebError(str(result.content), error_code=error_code)
        return _normalize_mcp_results(result.content, max_results=max_results)


def provider_from_env(env: dict[str, str] | None = None) -> SearchProvider:
    value = (env or os.environ).get("XCODE_AGENT_WEB_SEARCH_PROVIDER", "brave").lower()
    return provider_from_settings(value, env=env)


def provider_from_settings(
    provider: str,
    *,
    env: dict[str, str] | None = None,
    api_key_env: str | None = None,
    allow_user_env_fallback: bool = False,
) -> SearchProvider:
    value = provider.lower()
    if value == "fake":
        return FakeSearchProvider()
    if value == "mcp":
        return MCPSearchProvider()
    if value == "tavily":
        return TavilySearchProvider(
            env=env,
            api_key_env=api_key_env or default_api_key_env(value) or "TAVILY_API_KEY",
            allow_user_env_fallback=allow_user_env_fallback,
        )
    return BraveSearchProvider(
        env=env,
        api_key_env=api_key_env or default_api_key_env(value) or "BRAVE_SEARCH_API_KEY",
        allow_user_env_fallback=allow_user_env_fallback,
    )


def _urlopen_json(url: str, headers: dict[str, str], timeout_seconds: float) -> dict[str, Any]:
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read()
    data = json.loads(raw.decode("utf-8"))
    return data if isinstance(data, dict) else {}


def _urlopen_json_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: float,
) -> dict[str, Any]:
    raw_payload = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=raw_payload, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read()
    data = json.loads(raw.decode("utf-8"))
    return data if isinstance(data, dict) else {}


def _resolve_api_key(
    env: dict[str, str],
    api_key_env: str,
    *,
    allow_user_env_fallback: bool,
    user_env_reader: UserEnvReader,
) -> str | None:
    value = env.get(api_key_env)
    if value:
        return value
    if allow_user_env_fallback:
        return user_env_reader(api_key_env)
    return None


def _read_windows_user_env(key_name: str) -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, key_name)
    except OSError:
        return None
    return str(value) if value else None


def _query_with_filters(
    query: str,
    *,
    allowed_domains: list[str],
    blocked_domains: list[str],
) -> str:
    filters = [f"site:{domain}" for domain in allowed_domains]
    filters.extend(f"-site:{domain}" for domain in blocked_domains)
    return " ".join([query, *filters]).strip()


def _tavily_time_range(recency_days: int | None) -> str | None:
    if recency_days is None:
        return None
    if recency_days <= 1:
        return "day"
    if recency_days <= 7:
        return "week"
    if recency_days <= 31:
        return "month"
    if recency_days <= 366:
        return "year"
    return None


def _normalize_mcp_results(content: Any, *, max_results: int) -> list[SearchResult]:
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except json.JSONDecodeError as exc:
            raise WebError(
                "MCP search returned non-JSON text.",
                error_code="web.search.provider_unavailable",
            ) from exc
    raw_items = content.get("results", content) if isinstance(content, dict) else content
    if not isinstance(raw_items, list):
        raise WebError(
            "MCP search returned an unsupported shape.",
            error_code="web.search.provider_unavailable",
        )
    retrieved_at = utc_now_iso()
    results: list[SearchResult] = []
    for index, item in enumerate(raw_items[:max_results], start=1):
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if not url:
            continue
        results.append(
            SearchResult.create(
                title=str(item.get("title") or ""),
                url=url,
                snippet=str(item.get("snippet") or item.get("description") or ""),
                source=str(item.get("source") or _source_from_url(url)),
                published_at=str(item.get("published_at") or ""),
                rank=int(item.get("rank") or index),
                retrieved_at=str(item.get("retrieved_at") or retrieved_at),
            )
        )
    return results


def _source_from_url(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()

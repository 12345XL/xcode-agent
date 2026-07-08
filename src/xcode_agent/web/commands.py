from __future__ import annotations

from pathlib import Path
from typing import Any

from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.config.product import ProductConfigLoader
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.execution_context import ExecutionContext
from xcode_agent.events.event_bus import EventBus
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.web.cache import WebCache
from xcode_agent.web.errors import WebError
from xcode_agent.web.fetch_client import FetchClient
from xcode_agent.web.policy import WebPolicy
from xcode_agent.web.schemas import utc_now_iso
from xcode_agent.web.search_client import SearchProvider, provider_from_settings

_SEARCH_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "max_results": {"type": "integer"},
        "allowed_domains": {"type": "array", "items": {"type": "string"}},
        "blocked_domains": {"type": "array", "items": {"type": "string"}},
        "recency_days": {"type": "integer"},
    },
    "required": ["query"],
    "additionalProperties": False,
}

_SEARCH_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "result_id": {"type": "string"},
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "snippet": {"type": "string"},
                    "source": {"type": "string"},
                    "published_at": {"type": "string"},
                    "retrieved_at": {"type": "string"},
                    "rank": {"type": "integer"},
                },
                "required": [
                    "result_id",
                    "title",
                    "url",
                    "snippet",
                    "source",
                    "published_at",
                    "retrieved_at",
                    "rank",
                ],
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}

_FETCH_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string"},
        "max_content_chars": {"type": "integer"},
        "use_cache": {"type": "boolean"},
    },
    "required": ["url"],
    "additionalProperties": False,
}

_FETCH_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string"},
        "final_url": {"type": "string"},
        "title": {"type": "string"},
        "content_type": {"type": "string"},
        "text": {"type": "string"},
        "retrieved_at": {"type": "string"},
        "from_cache": {"type": "boolean"},
        "chunks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chunk_id": {"type": "string"},
                    "text": {"type": "string"},
                    "start_offset": {"type": "integer"},
                    "end_offset": {"type": "integer"},
                },
                "required": ["chunk_id", "text", "start_offset", "end_offset"],
            },
        },
    },
    "required": [
        "url",
        "final_url",
        "title",
        "content_type",
        "text",
        "chunks",
        "retrieved_at",
        "from_cache",
    ],
    "additionalProperties": False,
}


class WebSearchCommand(Command):
    name = "web.search"
    description = "Search public web sources and return citation-ready candidate results."
    requires_workspace = True
    risk_level = RiskLevel.LOW
    is_destructive = False
    input_schema = _SEARCH_INPUT_SCHEMA
    output_schema = _SEARCH_OUTPUT_SCHEMA
    timeout_seconds = 30

    def __init__(
        self,
        *,
        provider: SearchProvider | None = None,
        policy: WebPolicy | None = None,
    ) -> None:
        self.provider = provider
        self.policy = policy or WebPolicy()

    def execute(
        self,
        event_stream: EventStream | None = None,
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        query: str = "",
        max_results: int | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        recency_days: int | None = None,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        cache = WebCache(_require_workspace(context))
        try:
            redacted_query = self.policy.validate_query(query)
            result_limit, truncated = self.policy.clamp_results(max_results)
            self._emit(
                event_bus,
                context,
                "web.search.started",
                {"query": redacted_query, "max_results": result_limit},
            )
            provider = self.provider or _provider_for_context(context)
            results = provider.search(
                query=query,
                max_results=result_limit,
                allowed_domains=allowed_domains,
                blocked_domains=blocked_domains,
                recency_days=recency_days,
            )
            filtered = []
            for result in results:
                try:
                    self.policy.validate_url(
                        result.url,
                        allowed_domains=allowed_domains,
                        blocked_domains=blocked_domains,
                    )
                except WebError:
                    continue
                filtered.append(result)
            content = {"results": [result.to_dict() for result in filtered[:result_limit]]}
            retrieved_at = utc_now_iso()
            metadata = {
                "provider": provider.name,
                "count": len(content["results"]),
                "truncated": truncated or len(filtered) > result_limit,
                "redacted_query": redacted_query,
                "retrieved_at": retrieved_at,
            }
            cache.append_search_record(
                {"query": redacted_query, "content": content, "metadata": metadata}
            )
            self._emit(event_bus, context, "web.search.completed", metadata)
            return CommandResult(ok=True, content=content, metadata=metadata)
        except WebError as exc:
            return self._failure(event_bus, context, exc.error_code, str(exc))

    def _failure(
        self,
        event_bus: EventBus | None,
        context: ExecutionContext,
        error_code: str,
        error: str,
    ) -> CommandResult:
        payload = {"error_code": error_code, "error": error}
        self._emit(event_bus, context, "web.search.failed", payload)
        return CommandResult(
            ok=False,
            content={"error": error, "reason": error_code},
            metadata={"error_code": error_code, "reason": error_code},
        )

    def _emit(
        self,
        event_bus: EventBus | None,
        context: ExecutionContext,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        if event_bus is not None:
            event_bus.emit(event_type, turn_id=context.turn_id, source=self.name, payload=payload)


class WebFetchCommand(Command):
    name = "web.fetch"
    description = "Fetch a public HTTP(S) URL and return readable citation-ready text chunks."
    requires_workspace = True
    risk_level = RiskLevel.LOW
    is_destructive = False
    input_schema = _FETCH_INPUT_SCHEMA
    output_schema = _FETCH_OUTPUT_SCHEMA
    timeout_seconds = 30

    def __init__(
        self,
        *,
        client: FetchClient | None = None,
        policy: WebPolicy | None = None,
    ) -> None:
        self.client = client or FetchClient()
        self.policy = policy or WebPolicy()

    def execute(
        self,
        event_stream: EventStream | None = None,
        execution_context: ExecutionContext | None = None,
        event_bus: EventBus | None = None,
        url: str = "",
        max_content_chars: int | None = None,
        use_cache: bool = True,
        **kwargs: Any,
    ) -> CommandResult:
        context = _require_context(execution_context, self.name)
        cache = WebCache(_require_workspace(context))
        try:
            max_chars = self.policy.clamp_content_chars(max_content_chars)
            safe_url = self.policy.validate_url(url)
            redacted_url = self.policy.redact_url(safe_url)
            self._emit(event_bus, context, "web.fetch.started", {"url": redacted_url})
            if use_cache:
                cached = cache.get_fetch(safe_url)
                if cached is not None:
                    cached["from_cache"] = True
                    self._emit(event_bus, context, "web.fetch.cache_hit", {"url": redacted_url})
                    return CommandResult(ok=True, content=cached, metadata={"from_cache": True})
            document = self.client.fetch(safe_url, policy=self.policy, max_content_chars=max_chars)
            content = document.to_content()
            cache.put_fetch(safe_url, content)
            metadata = {
                "from_cache": False,
                "retrieved_at": document.retrieved_at,
                "content_type": document.content_type,
            }
            self._emit(event_bus, context, "web.fetch.completed", metadata)
            return CommandResult(ok=True, content=content, metadata=metadata)
        except WebError as exc:
            return self._failure(event_bus, context, exc.error_code, str(exc))

    def _failure(
        self,
        event_bus: EventBus | None,
        context: ExecutionContext,
        error_code: str,
        error: str,
    ) -> CommandResult:
        payload = {"error_code": error_code, "error": error}
        self._emit(event_bus, context, "web.fetch.failed", payload)
        return CommandResult(
            ok=False,
            content={"error": error, "reason": error_code},
            metadata={"error_code": error_code, "reason": error_code},
        )

    def _emit(
        self,
        event_bus: EventBus | None,
        context: ExecutionContext,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        if event_bus is not None:
            event_bus.emit(event_type, turn_id=context.turn_id, source=self.name, payload=payload)


def _require_context(context: ExecutionContext | None, command_name: str) -> ExecutionContext:
    if context is None:
        raise RuntimeError(f"{command_name} requires SessionRuntime ExecutionContext")
    return context


def _require_workspace(context: ExecutionContext) -> Path:
    if context.workspace is None:
        raise RuntimeError("web commands require a workspace")
    return context.workspace


def _provider_for_context(context: ExecutionContext) -> SearchProvider:
    env = dict(context.env)
    if provider_override := env.get("XCODE_AGENT_WEB_SEARCH_PROVIDER"):
        return provider_from_settings(
            provider_override,
            env=env,
            allow_user_env_fallback=True,
        )
    if context.workspace is None:
        return provider_from_settings(
            "brave",
            env=env,
            allow_user_env_fallback=True,
        )
    config = ProductConfigLoader(context.workspace).load_web_search_config()
    return provider_from_settings(
        config.provider,
        env=env,
        api_key_env=config.api_key_env,
        allow_user_env_fallback=True,
    )

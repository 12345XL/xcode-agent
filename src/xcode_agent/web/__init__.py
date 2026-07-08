__all__ = [
    "BraveSearchProvider",
    "FakeSearchProvider",
    "FetchClient",
    "MCPSearchProvider",
    "SearchProvider",
    "TavilySearchProvider",
    "WebFetchCommand",
    "WebPolicy",
    "WebSearchConfig",
    "WebSearchCommand",
]


def __getattr__(name: str):
    if name in {"WebFetchCommand", "WebSearchCommand"}:
        from xcode_agent.web.commands import WebFetchCommand, WebSearchCommand

        return {"WebFetchCommand": WebFetchCommand, "WebSearchCommand": WebSearchCommand}[name]
    if name == "FetchClient":
        from xcode_agent.web.fetch_client import FetchClient

        return FetchClient
    if name == "WebPolicy":
        from xcode_agent.web.policy import WebPolicy

        return WebPolicy
    if name == "WebSearchConfig":
        from xcode_agent.web.config import WebSearchConfig

        return WebSearchConfig
    if name in {
        "BraveSearchProvider",
        "FakeSearchProvider",
        "MCPSearchProvider",
        "SearchProvider",
        "TavilySearchProvider",
    }:
        from xcode_agent.web.search_client import (
            BraveSearchProvider,
            FakeSearchProvider,
            MCPSearchProvider,
            SearchProvider,
            TavilySearchProvider,
        )

        return {
            "BraveSearchProvider": BraveSearchProvider,
            "FakeSearchProvider": FakeSearchProvider,
            "MCPSearchProvider": MCPSearchProvider,
            "SearchProvider": SearchProvider,
            "TavilySearchProvider": TavilySearchProvider,
        }[name]
    raise AttributeError(name)

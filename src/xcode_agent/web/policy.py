from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from xcode_agent.web.errors import WebError
from xcode_agent.web.redaction import REDACTED, redact_text

_SENSITIVE_PARAM_RE = re.compile(
    r"(api[_-]?key|access[_-]?token|auth|authorization|bearer|password|secret|token)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WebPolicy:
    allowed_domains: list[str] = field(default_factory=list)
    blocked_domains: list[str] = field(default_factory=list)
    max_results: int = 10
    max_content_chars: int = 50_000

    def clamp_results(self, value: int | None, *, default: int = 5) -> tuple[int, bool]:
        requested = default if value is None else int(value)
        if requested < 0:
            raise WebError(
                "max_results must be non-negative",
                error_code="web.search.invalid_query",
            )
        clamped = min(requested, self.max_results)
        return clamped, requested > clamped

    def clamp_content_chars(self, value: int | None, *, default: int = 50_000) -> int:
        requested = default if value is None else int(value)
        if requested < 0:
            raise WebError(
                "max_content_chars must be non-negative",
                error_code="web.fetch.invalid_url",
            )
        return min(requested, self.max_content_chars)

    def validate_query(self, query: str) -> str:
        if not isinstance(query, str) or not query.strip():
            raise WebError(
                "web.search requires a non-empty query",
                error_code="web.search.invalid_query",
            )
        return self.redact_query(query.strip())

    def validate_url(
        self,
        url: str,
        *,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
    ) -> str:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"}:
            raise WebError(
                f"URL scheme is not allowed: {parts.scheme or '(missing)'}",
                error_code="web.fetch.invalid_url",
            )
        host = parts.hostname
        if not host:
            raise WebError("URL host is required", error_code="web.fetch.invalid_url")
        normalized_host = host.lower().rstrip(".")
        if normalized_host == "localhost" or normalized_host.endswith(".localhost"):
            raise WebError(
                "Localhost URLs are denied",
                error_code="web.fetch.private_network_denied",
            )
        self._validate_ip_host(normalized_host)
        effective_allowed = allowed_domains if allowed_domains is not None else self.allowed_domains
        effective_blocked = blocked_domains if blocked_domains is not None else self.blocked_domains
        if effective_allowed and not any(
            _domain_matches(normalized_host, item) for item in effective_allowed
        ):
            raise WebError(
                "URL domain is not in allowed_domains",
                error_code="web.fetch.url_not_allowed",
            )
        if any(_domain_matches(normalized_host, item) for item in effective_blocked):
            raise WebError("URL domain is blocked", error_code="web.fetch.url_not_allowed")
        return urlunsplit(parts)

    def redact_query(self, query: str) -> str:
        return redact_text(query)

    def redact_url(self, url: str) -> str:
        parts = urlsplit(redact_text(url))
        if not parts.query:
            return urlunsplit(parts)
        redacted_params = []
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            redacted_params.append(
                (key, REDACTED if _SENSITIVE_PARAM_RE.search(key) else redact_text(value))
            )
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(redacted_params), parts.fragment)
        )

    def _validate_ip_host(self, host: str) -> None:
        try:
            address = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            return
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            raise WebError(
                "Private network URLs are denied",
                error_code="web.fetch.private_network_denied",
            )


def _domain_matches(host: str, pattern: str) -> bool:
    normalized = pattern.lower().strip().lstrip(".")
    return host == normalized or host.endswith("." + normalized)

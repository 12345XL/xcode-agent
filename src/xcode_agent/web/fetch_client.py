from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from xcode_agent.web.errors import WebError
from xcode_agent.web.html_extractor import html_to_text, plain_text
from xcode_agent.web.policy import WebPolicy
from xcode_agent.web.schemas import FetchedDocument, chunk_text, utc_now_iso

_REDIRECT_CODES = {301, 302, 303, 307, 308}
_SUPPORTED_CONTENT_TYPES = {
    "application/json",
    "application/xhtml+xml",
    "text/html",
    "text/plain",
}


@dataclass(frozen=True)
class FetchResponse:
    url: str
    final_url: str
    content_type: str
    body: bytes


class FetchTransport(Protocol):
    def fetch(
        self,
        url: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
        policy: WebPolicy,
    ) -> FetchResponse:
        raise NotImplementedError


class FetchClient:
    def __init__(
        self,
        *,
        transport: FetchTransport | None = None,
        timeout_seconds: float = 20,
    ) -> None:
        self.transport = transport or UrllibFetchTransport()
        self.timeout_seconds = timeout_seconds

    def fetch(self, url: str, *, policy: WebPolicy, max_content_chars: int) -> FetchedDocument:
        safe_url = policy.validate_url(url)
        try:
            response = self.transport.fetch(
                safe_url,
                timeout_seconds=self.timeout_seconds,
                max_bytes=max_content_chars * 4 + 1,
                policy=policy,
            )
        except TimeoutError as exc:
            raise WebError("Fetch timed out.", error_code="web.fetch.timeout") from exc
        except urllib.error.HTTPError as exc:
            raise WebError(f"HTTP error: {exc.code}", error_code="web.fetch.http_error") from exc
        except urllib.error.URLError as exc:
            reason = str(exc.reason)
            error_code = (
                "web.fetch.timeout" if "timed out" in reason.lower() else "web.fetch.http_error"
            )
            raise WebError(f"Fetch failed: {reason}", error_code=error_code) from exc

        policy.validate_url(response.final_url)
        content_type = _normalize_content_type(response.content_type)
        if content_type not in _SUPPORTED_CONTENT_TYPES:
            raise WebError(
                f"Unsupported content type: {content_type}",
                error_code="web.fetch.unsupported_content_type",
            )

        text = response.body.decode(
            _encoding_from_content_type(response.content_type),
            errors="replace",
        )
        if content_type in {"text/html", "application/xhtml+xml"}:
            title, text = html_to_text(text)
        else:
            title, text = "", plain_text(text)
        if len(text) > max_content_chars:
            text = text[:max_content_chars]
        return FetchedDocument(
            url=safe_url,
            final_url=response.final_url,
            title=title,
            content_type=content_type,
            text=text,
            chunks=chunk_text(text),
            retrieved_at=utc_now_iso(),
            from_cache=False,
        )


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UrllibFetchTransport:
    def fetch(
        self,
        url: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
        policy: WebPolicy,
    ) -> FetchResponse:
        opener = urllib.request.build_opener(_NoRedirectHandler)
        current_url = url
        for _redirect in range(6):
            policy.validate_url(current_url)
            request = urllib.request.Request(
                current_url,
                headers={
                    "Accept": "text/html,text/plain,application/json",
                    "Accept-Encoding": "identity",
                    "User-Agent": "xcode-agent-web-fetch/1.0",
                },
            )
            try:
                with opener.open(request, timeout=timeout_seconds) as response:
                    body = response.read(max_bytes)
                    content_type = response.headers.get("Content-Type", "text/plain")
                    return FetchResponse(
                        url=url,
                        final_url=response.geturl(),
                        content_type=content_type,
                        body=body,
                    )
            except urllib.error.HTTPError as exc:
                if exc.code in _REDIRECT_CODES:
                    location = exc.headers.get("Location")
                    if not location:
                        raise WebError(
                            "Redirect missing Location header.",
                            error_code="web.fetch.http_error",
                        ) from exc
                    current_url = urllib.parse.urljoin(current_url, location)
                    policy.validate_url(current_url)
                    continue
                raise
        raise WebError("Too many redirects.", error_code="web.fetch.http_error")


def _normalize_content_type(value: str) -> str:
    return value.split(";", 1)[0].strip().lower() or "text/plain"


def _encoding_from_content_type(value: str) -> str:
    for part in value.split(";"):
        part = part.strip()
        if part.lower().startswith("charset="):
            return part.split("=", 1)[1].strip() or "utf-8"
    return "utf-8"

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str
    published_at: str
    retrieved_at: str
    rank: int
    result_id: str = ""

    @classmethod
    def create(
        cls,
        *,
        title: str,
        url: str,
        snippet: str = "",
        source: str = "",
        published_at: str = "",
        rank: int,
        retrieved_at: str | None = None,
    ) -> SearchResult:
        stable_id = "webres_" + sha256(url.encode("utf-8")).hexdigest()[:12]
        return cls(
            result_id=stable_id,
            title=title,
            url=url,
            snippet=snippet,
            source=source,
            published_at=published_at,
            retrieved_at=retrieved_at or utc_now_iso(),
            rank=rank,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WebSearchOutput:
    results: list[SearchResult]

    def to_content(self) -> dict[str, Any]:
        return {"results": [result.to_dict() for result in self.results]}


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    text: str
    start_offset: int
    end_offset: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FetchedDocument:
    url: str
    final_url: str
    title: str
    content_type: str
    text: str
    chunks: list[DocumentChunk]
    retrieved_at: str
    from_cache: bool = False

    def to_content(self) -> dict[str, Any]:
        data = asdict(self)
        data["chunks"] = [chunk.to_dict() for chunk in self.chunks]
        return data


def chunk_text(text: str, *, max_chunk_chars: int = 4_000) -> list[DocumentChunk]:
    if not text:
        return []
    chunks: list[DocumentChunk] = []
    start = 0
    index = 1
    while start < len(text):
        end = min(start + max_chunk_chars, len(text))
        if end < len(text):
            boundary = text.rfind("\n", start, end)
            if boundary > start + max_chunk_chars // 2:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(
                DocumentChunk(
                    chunk_id=f"chunk_{index}",
                    text=chunk,
                    start_offset=start,
                    end_offset=end,
                )
            )
            index += 1
        start = max(end, start + 1)
    return chunks


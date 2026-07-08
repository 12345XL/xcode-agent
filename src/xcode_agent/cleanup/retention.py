from __future__ import annotations

from datetime import UTC, datetime, timedelta


def parse_age(value: str) -> timedelta:
    text = value.strip().lower()
    if text.endswith("d"):
        return timedelta(days=int(text[:-1]))
    if text.endswith("h"):
        return timedelta(hours=int(text[:-1]))
    if text.endswith("m"):
        return timedelta(minutes=int(text[:-1]))
    return timedelta(days=int(text))


def older_than(timestamp: float, age: timedelta) -> bool:
    cutoff = datetime.now(UTC) - age
    modified = datetime.fromtimestamp(timestamp, tz=UTC)
    return modified < cutoff

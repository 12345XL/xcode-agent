from __future__ import annotations

from pathlib import Path

from xcode_agent.core.event_stream import EventStream


class ConfigStore:
    """Tiny Phase A config store.

    Phase A keeps this intentionally simple. Later phases can replace it with
    TOML parsing while preserving the call site.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def exists(self) -> bool:
        return self.path.exists()

    def read_text(self, event_stream: EventStream | None = None) -> str:
        if not self.path.exists():
            if event_stream is not None:
                event_stream.emit("config.loaded", {"path": str(self.path), "exists": False})
            return ""
        content = self.path.read_text(encoding="utf-8")
        if event_stream is not None:
            event_stream.emit("config.loaded", {"path": str(self.path), "exists": True})
        return content

    def write_text(self, text: str) -> None:
        self.path.write_text(text, encoding="utf-8")

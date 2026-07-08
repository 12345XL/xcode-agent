from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any

from xcode_agent.web.redaction import redact_value


class WebCache:
    def __init__(self, workspace: str | Path) -> None:
        self.root = Path(workspace) / ".xcode" / "web"
        self.fetch_dir = self.root / "fetch"

    def ensure(self) -> None:
        self.fetch_dir.mkdir(parents=True, exist_ok=True)

    def append_search_record(self, record: dict[str, Any]) -> None:
        self.ensure()
        path = self.root / "search_registry.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(redact_value(record), ensure_ascii=False, sort_keys=True) + "\n")

    def get_fetch(self, url: str) -> dict[str, Any] | None:
        path = self._fetch_path(url)
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else None

    def put_fetch(self, url: str, document: dict[str, Any]) -> None:
        self.ensure()
        with self._fetch_path(url).open("w", encoding="utf-8") as f:
            json.dump(redact_value(document), f, ensure_ascii=False, indent=2, sort_keys=True)

    def _fetch_path(self, url: str) -> Path:
        digest = sha256(url.encode("utf-8")).hexdigest()
        return self.fetch_dir / f"{digest}.json"

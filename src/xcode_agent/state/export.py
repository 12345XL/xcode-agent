from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from xcode_agent.reports.redaction import redact_text, redact_value


class StateExporter:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.state_dir = self.root / ".xcode"

    def export(self, output: str | Path) -> dict[str, Any]:
        output_path = Path(output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        files = []
        with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if self.state_dir.exists():
                for path in sorted(self.state_dir.rglob("*")):
                    if not path.is_file() or path == output_path:
                        continue
                    relative = path.relative_to(self.state_dir)
                    archive.writestr(str(relative).replace("\\", "/"), self._redacted_bytes(path))
                    files.append(str(relative))
        return {"output": str(output_path), "file_count": len(files), "files": files}

    def _redacted_bytes(self, path: Path) -> bytes:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return b"[binary state omitted]"
        if path.suffix == ".json":
            try:
                return (
                    json.dumps(redact_value(json.loads(text)), ensure_ascii=False, indent=2)
                    + "\n"
                ).encode("utf-8")
            except json.JSONDecodeError:
                return redact_text(text).encode("utf-8")
        if path.suffix == ".jsonl":
            rows = []
            for line in text.splitlines():
                if not line.strip():
                    continue
                try:
                    rows.append(json.dumps(redact_value(json.loads(line)), ensure_ascii=False))
                except json.JSONDecodeError:
                    rows.append(redact_text(line))
            return ("\n".join(rows) + ("\n" if rows else "")).encode("utf-8")
        return redact_text(text).encode("utf-8")

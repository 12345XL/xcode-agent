from __future__ import annotations

import json
from pathlib import Path

from xcode_agent.observability.errors import ObservabilityError
from xcode_agent.workspace.workspace import Workspace


class TraceExplorer:
    def __init__(self, root: str | Path) -> None:
        self.workspace = Workspace.load(root)
        self.traces_dir = self.workspace.layout.traces_dir

    def list_traces(self) -> list[dict[str, object]]:
        if not self.traces_dir.exists():
            return []
        return [
            {
                "trace_id": path.stem,
                "path": str(path),
                "size": path.stat().st_size,
            }
            for path in sorted(self.traces_dir.glob("*.jsonl"))
        ]

    def show(self, trace_id: str) -> list[dict]:
        path = self.traces_dir / f"{self.resolve_trace_id(trace_id)}.jsonl"
        if not path.exists():
            raise ObservabilityError("Trace not found.", error_code="trace.not_found")
        return self._read_trace(path)

    def resolve_trace_id(self, trace_or_run_id: str) -> str:
        direct_path = self.traces_dir / f"{trace_or_run_id}.jsonl"
        if direct_path.exists():
            return trace_or_run_id
        for item in self.list_traces():
            trace_id = str(item["trace_id"])
            path = self.traces_dir / f"{trace_id}.jsonl"
            for event in self._read_trace(path):
                if event.get("turn_id") == trace_or_run_id:
                    return trace_id
                payload = event.get("payload", {})
                if isinstance(payload, dict) and payload.get("run_id") == trace_or_run_id:
                    return trace_id
        raise ObservabilityError("Trace not found.", error_code="trace.not_found")

    def _read_trace(self, path: Path) -> list[dict]:
        rows: list[dict] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows

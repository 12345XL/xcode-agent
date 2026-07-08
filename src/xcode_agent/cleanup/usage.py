from __future__ import annotations

from pathlib import Path
from typing import Any

from xcode_agent.workspace.workspace import Workspace

CATEGORIES = {
    "traces": ("traces", "*.jsonl"),
    "checkpoints": ("checkpoints", "**/*.json"),
    "approvals": ("approval", "*.json"),
    "patches": ("patches", "*.json"),
    "patch_audit": ("audit", "patch_records.jsonl"),
    "lock_audit": ("audit", "lock_records.jsonl"),
    "run_reports": ("reports", "*"),
    "runs": ("runs", "*.json"),
    "locks": ("locks", "*.json"),
}


class StateUsage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.workspace = Workspace.load(self.root)
        self.state_dir = self.workspace.layout.state_dir

    def report(self) -> dict[str, Any]:
        categories = {}
        total_bytes = 0
        total_count = 0
        for category, (directory_name, pattern) in CATEGORIES.items():
            directory = self.state_dir / directory_name
            files = (
                [path for path in directory.glob(pattern) if path.is_file()]
                if directory.exists()
                else []
            )
            bytes_used = sum(path.stat().st_size for path in files)
            categories[category] = {
                "count": len(files),
                "bytes": bytes_used,
            }
            total_bytes += bytes_used
            total_count += len(files)
        return {
            "state_dir": str(self.state_dir),
            "total_count": total_count,
            "total_bytes": total_bytes,
            "categories": categories,
        }

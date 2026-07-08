from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from xcode_agent.core.errors import ToolValidationError
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata


class ContentSearchTool(Tool):
    metadata = ToolMetadata(
        name="ContentSearch",
        description="Search text content in workspace files.",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "pattern": {"type": "string", "default": "**/*"},
                "limit": {"type": "integer"},
                "max_files": {"type": "integer"},
                "max_bytes_per_file": {"type": "integer"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        output_schema={
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer"},
                    "text": {"type": "string"},
                },
                "required": ["path", "line", "text"],
            },
        },
        risk_level=RiskLevel.LOW,
        is_read_only=True,
        is_concurrency_safe=True,
        requires_workspace=True,
        search_hint="grep text content in workspace",
    )

    def validate_input(self, arguments: dict[str, Any]) -> None:
        if not isinstance(arguments.get("query"), str) or not arguments["query"]:
            raise ToolValidationError("ContentSearch requires non-empty string argument: query")
        for key in ("limit", "max_files", "max_bytes_per_file"):
            if key in arguments and arguments[key] < 0:
                raise ToolValidationError(
                    f"ContentSearch requires non-negative integer argument: {key}"
                )

    def call(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        assert context.workspace is not None
        query = arguments["query"]
        pattern = arguments.get("pattern", "**/*")
        limit = int(arguments.get("limit", 50))
        max_files = int(arguments.get("max_files", 1000))
        max_bytes_per_file = int(arguments.get("max_bytes_per_file", 1_000_000))
        matches: list[dict[str, Any]] = []
        searched_files = 0
        matched_paths: set[str] = set()
        skipped_files = 0
        skipped_reasons: Counter[str] = Counter()
        truncated = False

        for path in sorted(context.workspace.root.glob(pattern)):
            if not path.is_file():
                continue
            try:
                safe = context.workspace.path_guard.resolve(path)
            except Exception:
                skipped_files += 1
                skipped_reasons["path_denied"] += 1
                continue

            if searched_files >= max_files:
                truncated = True
                break

            stat = safe.stat()
            if stat.st_size > max_bytes_per_file:
                skipped_files += 1
                skipped_reasons["too_large"] += 1
                continue

            if _is_binary(safe):
                skipped_files += 1
                skipped_reasons["binary"] += 1
                continue

            try:
                text = safe.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                skipped_files += 1
                skipped_reasons["decode_error"] += 1
                continue
            except OSError:
                skipped_files += 1
                skipped_reasons["read_error"] += 1
                continue

            searched_files += 1
            rel_path = str(safe.relative_to(context.workspace.root))
            for idx, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    matched_paths.add(rel_path)
                    matches.append({"path": rel_path, "line": idx, "text": line})
                    if len(matches) >= limit:
                        truncated = True
                        return self._result(
                            matches,
                            searched_files,
                            len(matched_paths),
                            skipped_files,
                            skipped_reasons,
                            truncated,
                        )
        return self._result(
            matches,
            searched_files,
            len(matched_paths),
            skipped_files,
            skipped_reasons,
            truncated,
        )

    def _result(
        self,
        matches: list[dict[str, Any]],
        searched_files: int,
        matched_files: int,
        skipped_files: int,
        skipped_reasons: Counter[str],
        truncated: bool,
    ) -> ToolResult:
        return ToolResult(
            name=self.name,
            ok=True,
            content=matches,
            metadata={
                "searched_files": searched_files,
                "matched_files": matched_files,
                "skipped_files": skipped_files,
                "skipped_reasons": dict(skipped_reasons),
                "truncated": truncated,
            },
        )


def _is_binary(path: Path) -> bool:
    with path.open("rb") as f:
        sample = f.read(4096)
    return b"\0" in sample

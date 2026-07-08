from __future__ import annotations

from typing import Any

from xcode_agent.core.errors import ToolValidationError
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata


class FileSearchTool(Tool):
    metadata = ToolMetadata(
        name="FileSearch",
        description="Find files in the workspace by glob pattern.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
        output_schema={"type": "array", "items": {"type": "string"}},
        risk_level=RiskLevel.LOW,
        is_read_only=True,
        is_concurrency_safe=True,
        requires_workspace=True,
        search_hint="glob file names in workspace",
    )

    def validate_input(self, arguments: dict[str, Any]) -> None:
        if not isinstance(arguments.get("pattern"), str) or not arguments["pattern"]:
            raise ToolValidationError("FileSearch requires non-empty string argument: pattern")
        if "limit" in arguments and arguments["limit"] < 0:
            raise ToolValidationError("FileSearch requires non-negative integer argument: limit")

    def call(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        assert context.workspace is not None
        pattern = arguments["pattern"]
        limit = int(arguments.get("limit", 100))
        matches: list[str] = []
        skipped = 0
        truncated = False
        for path in sorted(context.workspace.root.glob(pattern)):
            if path.is_file():
                try:
                    safe = context.workspace.path_guard.resolve(path)
                except Exception:
                    skipped += 1
                    continue
                if len(matches) >= limit:
                    truncated = True
                    break
                matches.append(str(safe.relative_to(context.workspace.root)))
        return ToolResult(
            name=self.name,
            ok=True,
            content=matches,
            metadata={
                "count": len(matches),
                "limit": limit,
                "truncated": truncated,
                "skipped": skipped,
            },
        )

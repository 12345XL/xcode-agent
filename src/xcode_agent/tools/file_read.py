from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from xcode_agent.core.errors import ToolValidationError
from xcode_agent.core.runtime_types import ToolResult
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.tools.base import Tool, ToolContext, ToolMetadata

DEFAULT_MAX_BYTES = 1_000_000
BINARY_SAMPLE_BYTES = 4096


class FileReadTool(Tool):
    metadata = ToolMetadata(
        name="FileRead",
        description="Read a text file inside the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "encoding": {"type": "string"},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
                "max_bytes": {"type": "integer"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        output_schema={"type": "string"},
        risk_level=RiskLevel.LOW,
        is_read_only=True,
        is_concurrency_safe=True,
        requires_workspace=True,
        search_hint="read file content by relative path",
    )

    def validate_input(self, arguments: dict[str, Any]) -> None:
        if not isinstance(arguments.get("path"), str) or not arguments["path"]:
            raise ToolValidationError("FileRead requires non-empty string argument: path")
        for key in ("offset", "limit", "max_bytes"):
            if key in arguments and arguments[key] < 0:
                raise ToolValidationError(f"FileRead requires non-negative integer argument: {key}")

    def call(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        assert context.workspace is not None
        path = context.workspace.path_guard.resolve(arguments["path"])
        if not path.is_file():
            raise ToolValidationError(f"FileRead path is not a file: {path}")

        encoding = arguments.get("encoding", "utf-8")
        offset = int(arguments.get("offset", 0))
        requested_limit = arguments.get("limit")
        max_bytes = int(arguments.get("max_bytes", DEFAULT_MAX_BYTES))
        stat = path.stat()
        content_hash = _hash_file(path)
        is_binary = _is_binary(path)

        metadata = {
            "path": str(path),
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "content_hash": content_hash,
            "is_binary": is_binary,
            "encoding": encoding,
            "is_partial": False,
            "offset": offset,
            "limit": requested_limit,
            "truncated": False,
        }

        if is_binary:
            return ToolResult(
                name=self.name,
                ok=False,
                content={"error": "FileRead does not read binary files", "reason": "binary_file"},
                metadata=metadata,
            )

        available = max(stat.st_size - offset, 0)
        if requested_limit is None:
            read_limit = min(available, max_bytes)
        else:
            read_limit = min(int(requested_limit), max_bytes, available)
        truncated = offset > 0 or read_limit < available
        metadata["is_partial"] = truncated
        metadata["truncated"] = read_limit < available

        with path.open("rb") as f:
            f.seek(offset)
            raw = f.read(read_limit)
        try:
            content = raw.decode(encoding)
        except UnicodeDecodeError as exc:
            return ToolResult(
                name=self.name,
                ok=False,
                content={"error": str(exc), "reason": "decode_error"},
                metadata={**metadata, "decode_error": str(exc)},
            )

        return ToolResult(
            name=self.name,
            ok=True,
            content=content,
            metadata=metadata,
        )


def _hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_binary(path: Path) -> bool:
    with path.open("rb") as f:
        sample = f.read(BINARY_SAMPLE_BYTES)
    return b"\0" in sample

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from xcode_agent.config.product import CONFIG_DIR_NAME

TEMPLATE_MARKER = "xcode-agent:init-template:v1"

XCODE_TEMPLATE = f"""<!-- {TEMPLATE_MARKER} -->
# Xcode Agent Workspace

This file gives xcode-agent project-local guidance.

## Safety Rules

- Keep file edits inside this workspace.
- Use the patch flow for project changes: create, preview, approve, apply.
- Do not store API keys or provider secrets in repository files.
- Configure a real model profile and keep API keys in environment variables.

## First Run

```bash
xcode-agent config validate
xcode-agent model check default
xcode-agent agent run "Inspect workspace and finish." --plan --model default
```
"""

CONFIG_TEMPLATE = f"""# {TEMPLATE_MARKER}
# Workspace config for xcode-agent.
# Do not put API keys or provider secrets in this file.

mode = "local"
policy_profile = "default"
sandbox_profile = "local_restricted"
model_profile = "default"

[api]
host = "127.0.0.1"
port = 8765
allow_remote = false

[web.search]
provider = "brave"
api_key_env = "BRAVE_SEARCH_API_KEY"

[mcp]
enabled = false
autostart = false
tool_prefix = "external.mcp"
connect_timeout_seconds = 30
call_timeout_seconds = 120
allowed_tools = []

# Example:
# [mcp.servers.filesystem]
# enabled = true
# transport = "stdio"
# command = "npx"
# args = ["-y", "@modelcontextprotocol/server-filesystem", "."]
# cwd = "."
"""

MODELS_TEMPLATE = f"""# {TEMPLATE_MARKER}
# Model profiles for xcode-agent.
# Real API keys are read from environment variables, not this file.

[models.fake]
provider = "fake"
model = "fake"
timeout_seconds = 1
max_retries = 0
temperature = 0.0

[models.default]
provider = "openai-compatible"
model = "gpt-4.1-mini"
base_url = "https://api.openai.com/v1"
api_key_env = "OPENAI_API_KEY"
timeout_seconds = 60
max_retries = 2
temperature = 0.2
context_window_tokens = 1047576
max_output_tokens = 32768
reasoning_reserve_tokens = 0
summary_reserve_tokens = 20000
compact_buffer_tokens = 13000
provider_error_margin_tokens = 10000
"""


@dataclass(frozen=True)
class InitFileResult:
    path: Path
    status: str
    backup_path: Path | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "path": str(self.path),
            "status": self.status,
            "backup_path": str(self.backup_path) if self.backup_path is not None else None,
        }


@dataclass(frozen=True)
class ProductInitResult:
    root: Path
    files: list[InitFileResult]
    next_steps: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "root": str(self.root),
            "files": [file_result.to_dict() for file_result in self.files],
            "next_steps": self.next_steps,
        }


class ProductInitializer:
    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()

    def initialize(self, *, force: bool = False) -> ProductInitResult:
        if not self.root.exists():
            raise FileNotFoundError(f"Workspace root does not exist: {self.root}")
        if not self.root.is_dir():
            raise NotADirectoryError(f"Workspace root is not a directory: {self.root}")

        config_dir = self._ensure_inside(self.root / CONFIG_DIR_NAME)
        config_dir.mkdir(parents=True, exist_ok=True)

        files = [
            self._write_template(self.root / "XCODE.md", XCODE_TEMPLATE, force=force),
            self._write_template(config_dir / "config.toml", CONFIG_TEMPLATE, force=force),
            self._write_template(config_dir / "models.toml", MODELS_TEMPLATE, force=force),
        ]
        return ProductInitResult(root=self.root, files=files, next_steps=first_run_next_steps())

    def _write_template(self, path: Path, content: str, *, force: bool) -> InitFileResult:
        target = self._ensure_inside(path)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return InitFileResult(path=target, status="created")

        existing = target.read_text(encoding="utf-8")
        if not force:
            status = (
                "existing_template_preserved" if is_generated_template(existing) else "preserved"
            )
            return InitFileResult(
                path=target,
                status=status,
            )

        backup_path = None
        if not is_generated_template(existing):
            backup_path = self._next_backup_path(target)
            backup_path.write_text(existing, encoding="utf-8")
        target.write_text(content, encoding="utf-8")
        return InitFileResult(
            path=target,
            status=("overwritten_template" if backup_path is None else "backed_up_and_overwritten"),
            backup_path=backup_path,
        )

    def _next_backup_path(self, path: Path) -> Path:
        base = self._ensure_inside(Path(f"{path}.bak"))
        if not base.exists():
            return base
        for index in range(1, 1000):
            candidate = self._ensure_inside(Path(f"{path}.bak.{index}"))
            if not candidate.exists():
                return candidate
        raise RuntimeError(f"Could not allocate backup path for {path}")

    def _ensure_inside(self, path: Path) -> Path:
        resolved = path.resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"Init path escapes workspace: {resolved}") from exc
        return resolved


def is_generated_template(content: str) -> bool:
    return TEMPLATE_MARKER in content


def first_run_next_steps() -> list[str]:
    return [
        "xcode-agent config validate",
        "Set OPENAI_API_KEY in your shell for the default profile.",
        "Set BRAVE_SEARCH_API_KEY or configure [web.search] for another search provider.",
        "xcode-agent model check default",
        'xcode-agent agent run "Inspect workspace and finish." --plan --model default',
    ]


def python_version_check() -> dict[str, object]:
    return {
        "version": sys.version.split()[0],
        "ok": sys.version_info >= (3, 12),
        "required": ">=3.12",
    }

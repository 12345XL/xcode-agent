from __future__ import annotations

from pathlib import Path


class ProjectRules:
    filenames = ("XCODE.md", "AGENTS.md")
    fallback = (
        "Project rules fallback:\n"
        "- Phase C is Single Agent Runtime.\n"
        "- Agent file edits must use patch.create, patch.preview, patch.apply, "
        "or patch.rollback.\n"
        "- Tool execution must go through SessionRuntime and PermissionPipeline.\n"
        "- Changes to phase definitions, roadmap, deliverables, or milestone meaning "
        "require explicit user confirmation before execution.\n"
    )

    @classmethod
    def load(cls, root: Path) -> str:
        chunks: list[str] = []
        for filename in cls.filenames:
            path = root / filename
            if path.exists() and path.is_file():
                chunks.append(f"# {filename}\n" + path.read_text(encoding="utf-8"))
        return "\n\n".join(chunks)

    @classmethod
    def load_with_warnings(cls, root: Path) -> tuple[str, list[str]]:
        rules = cls.load(root)
        warnings: list[str] = []
        if not (root / "XCODE.md").exists():
            warnings.append("XCODE.md was not found; fallback project rules were used.")
        if not rules:
            rules = cls.fallback
        return rules, warnings

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from xcode_agent.context.budget import ContextBudget
from xcode_agent.context.project_rules import ProjectRules


@dataclass(frozen=True)
class ContextBundle:
    project_rules: str
    metadata: dict[str, str]
    content: str = ""
    warnings: list[str] = field(default_factory=list)


class ContextAssembler:
    """Build bounded context for the single-agent runtime."""

    def __init__(self, budget: ContextBudget | None = None) -> None:
        self.budget = budget or ContextBudget()

    def assemble_for_workspace(self, root: str | Path) -> ContextBundle:
        root_path = Path(root).resolve()
        rules = self.budget.trim(ProjectRules.load(root_path))
        return ContextBundle(project_rules=rules, metadata={"root": str(root_path)}, content=rules)

    def assemble_for_agent(
        self,
        *,
        root: str | Path,
        task: str,
        commands: list[dict[str, Any]] | None = None,
        recent_summary: str | None = None,
    ) -> ContextBundle:
        root_path = Path(root).resolve()
        project_rules, warnings = ProjectRules.load_with_warnings(root_path)
        readme = self._read_optional(root_path / "README.md")
        command_lines = self._format_commands(commands or [])
        sections = [
            "# Xcode Agent Context",
            "Current phase: Phase C - Single Agent Runtime.",
            "User task:\n" + task,
            "Project rules:\n" + self.budget.trim_file(project_rules),
            "Workspace info:\n" + f"root: {root_path}",
            "Available commands:\n" + command_lines,
            "Safety rules:\n" + self._safety_rules(),
        ]
        if readme:
            sections.append("README summary:\n" + self.budget.trim_file(readme))
        if recent_summary:
            sections.append("Recent summary:\n" + self.budget.trim_tool_result(recent_summary))
        if warnings:
            sections.append("Warnings:\n" + "\n".join(f"- {warning}" for warning in warnings))
        content = self.budget.trim("\n\n".join(sections))
        return ContextBundle(
            project_rules=self.budget.trim(project_rules),
            metadata={"root": str(root_path), "phase": "Phase C"},
            content=content,
            warnings=warnings,
        )

    def _read_optional(self, path: Path) -> str:
        if not path.exists() or not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    def _format_commands(self, commands: list[dict[str, Any]]) -> str:
        if not commands:
            return "\n".join(
                [
                    "- workspace.info",
                    "- tool.list",
                    "- patch.create",
                    "- patch.preview",
                    "- patch.apply",
                    "- patch.rollback",
                ]
            )
        return "\n".join(
            f"- {command['name']}: {command.get('description', '')}" for command in commands
        )

    def _safety_rules(self) -> str:
        return "\n".join(
            [
                "- Use tools only when they are needed to answer the current user request.",
                "- For explanations, identity questions, status questions, or capability "
                "overviews, finish directly without inspecting the workspace.",
                "- If the explanation asks about a specific file, path, symbol, or current "
                "repository content, inspect the relevant context first, but still avoid "
                "validation commands unless validation is explicitly requested or files changed.",
                "- Do not run validation commands such as run.pytest, run.ruff, "
                "run.compileall, or git.diff unless files were changed or the user "
                "explicitly asks to inspect or verify.",
                "- Finish as soon as enough information is available; do not spend "
                "remaining step budget just because steps are available.",
                "- AgentRuntime decides the next controlled action.",
                "- SessionRuntime executes every tool action.",
                "- PermissionPipeline remains enforced for workspace and path safety.",
                "- File edits must go through Phase B patch commands.",
                "- AgentRuntime must not directly write files or run arbitrary shell commands.",
                "- Phase definition, roadmap, deliverable, or milestone changes "
                "require user confirmation.",
                "- Phase C does not implement multi-agent, advanced planning, MCP "
                "integration, or UI.",
            ]
        )

from __future__ import annotations

from pathlib import Path

from xcode_agent.context.models_v2 import ContextItem, ContextRequest
from xcode_agent.context.project_rules import ProjectRules
from xcode_agent.workspace.workspace import Workspace


class ContextRetriever:
    def retrieve(
        self,
        request: ContextRequest,
        *,
        root: str | Path,
    ) -> tuple[list[ContextItem], list[str]]:
        root_path = Path(root).resolve()
        workspace = Workspace.load(root_path)
        items: list[ContextItem] = []
        warnings: list[str] = []

        project_rules, rule_warnings = ProjectRules.load_with_warnings(root_path)
        warnings.extend(rule_warnings)
        items.append(
            ContextItem.create(
                source="project_rules",
                title="XCODE.md / Project Rules",
                content=project_rules,
                relevance_score=100.0,
                reason="Always include project rules and safety boundaries.",
                metadata={"sticky": True},
            )
        )
        self._add_runtime_policy(items)
        self._add_optional_file(items, workspace, "README.md", "README")
        self._add_docs(items, workspace)
        self._add_plan(items, request)
        self._add_skills(items, request)
        self._add_observations(items, request)
        self._add_memory(items, request)
        self._add_commands(items, request)
        return items, warnings

    def _add_runtime_policy(self, items: list[ContextItem]) -> None:
        items.append(
            ContextItem.create(
                source="runtime_policy",
                title="Runtime Response Policy",
                content="\n".join(
                    [
                        "- Use tools only when needed to answer the current user request.",
                        "- For explanations, identity questions, status questions, or "
                        "capability overviews, finish directly without inspecting the workspace.",
                        "- If the explanation asks about a specific file, path, symbol, or "
                        "current repository content, inspect the relevant context first, but "
                        "still avoid validation commands unless validation is explicitly "
                        "requested or files changed.",
                        "- Do not run validation commands such as run.pytest, run.ruff, "
                        "run.compileall, or git.diff unless files were changed or the user "
                        "explicitly asks to inspect or verify.",
                        "- Finish as soon as enough information is available; do not spend "
                        "remaining step budget just because steps are available.",
                    ]
                ),
                relevance_score=95.0,
                reason="Runtime response policy should always guide tool use.",
                metadata={"sticky": True},
            )
        )

    def _add_optional_file(
        self,
        items: list[ContextItem],
        workspace: Workspace,
        relative_path: str,
        title: str,
    ) -> None:
        path = workspace.path_guard.resolve(relative_path)
        if not path.exists() or not path.is_file():
            return
        items.append(
            ContextItem.create(
                source=relative_path,
                title=title,
                content=path.read_text(encoding="utf-8"),
                metadata={"path": relative_path},
            )
        )

    def _add_docs(self, items: list[ContextItem], workspace: Workspace) -> None:
        docs_dir = workspace.path_guard.resolve("docs")
        if not docs_dir.exists() or not docs_dir.is_dir():
            return
        for path in sorted(docs_dir.glob("*.md"))[:8]:
            resolved = workspace.path_guard.resolve(path.relative_to(workspace.root))
            content = resolved.read_text(encoding="utf-8")
            relative = path.relative_to(workspace.root).as_posix()
            items.append(
                ContextItem.create(
                    source=relative,
                    title=f"Docs: {path.name}",
                    content=content[:6000],
                    metadata={"path": relative},
                )
            )

    def _add_plan(self, items: list[ContextItem], request: ContextRequest) -> None:
        if request.plan is None:
            return
        lines = [f"Goal: {request.plan.goal}", f"Status: {request.plan.status.value}"]
        for step in request.plan.steps:
            lines.append(
                f"{step.index}. [{step.kind}] {step.description} "
                f"tools={step.suggested_tools} context={step.required_context}"
            )
        items.append(
            ContextItem.create(
                source="plan",
                title="Task Plan",
                content="\n".join(lines),
                metadata={"plan_id": request.plan.plan_id, "sticky": True},
            )
        )

    def _add_skills(self, items: list[ContextItem], request: ContextRequest) -> None:
        for skill in request.selected_skills:
            lines = [
                f"Skill: {skill.name}",
                skill.description,
                "Triggers: " + ", ".join(skill.triggers),
                "Recommended tools: " + ", ".join(skill.recommended_tools),
                "Safety rules:",
                *[f"- {rule}" for rule in skill.safety_rules],
            ]
            for context_rule in skill.context_rules:
                lines.append(
                    f"Context rule {context_rule.name}: include {context_rule.include_patterns}"
                )
            items.append(
                ContextItem.create(
                    source="skill",
                    title=f"Skill: {skill.name}",
                    content="\n".join(lines),
                    metadata={"skill_id": skill.skill_id, "skill_name": skill.name, "sticky": True},
                )
            )

    def _add_observations(self, items: list[ContextItem], request: ContextRequest) -> None:
        for observation in request.recent_observations[-6:]:
            items.append(
                ContextItem.create(
                    source="observation",
                    title=f"Observation: {observation.action_id}",
                    content=observation.summary,
                    metadata={
                        "observation_id": observation.observation_id,
                        "status": observation.status,
                        "error_code": observation.error_code,
                    },
                )
            )

    def _add_memory(self, items: list[ContextItem], request: ContextRequest) -> None:
        for memory_item in request.memory_items[-10:]:
            if hasattr(memory_item, "to_context_item"):
                items.append(memory_item.to_context_item())
                continue
            content = getattr(memory_item, "content", "")
            if not isinstance(content, str) or not content:
                continue
            kind = str(getattr(memory_item, "kind", "memory"))
            source = str(getattr(memory_item, "source", "unknown"))
            items.append(
                ContextItem.create(
                    source=f"memory:{source}",
                    title=f"Memory: {kind}",
                    content=content,
                    reason="recent context memory",
                    metadata={"kind": kind},
                )
            )

    def _add_commands(self, items: list[ContextItem], request: ContextRequest) -> None:
        if not request.available_commands:
            return
        items.append(
            ContextItem.create(
                source="commands",
                title="Available Commands",
                content="\n".join(f"- {command}" for command in request.available_commands),
                metadata={"sticky": True},
            )
        )

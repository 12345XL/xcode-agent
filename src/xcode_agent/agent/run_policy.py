from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Literal

TaskIntent = Literal[
    "explanation",
    "capability",
    "inspection",
    "implementation",
    "debugging",
    "validation",
]

VALIDATION_TOOLS = frozenset(
    {
        "git.diff",
        "run.compileall",
        "run.pytest",
        "run.ruff",
    }
)

_CAPABILITY_PATTERNS = (
    r"你是谁",
    r"你.*能.*做",
    r"你.*支持.*工具",
    r"你.*有哪些.*工具",
    r"你.*有哪些.*功能",
    r"本地文件搜索功能",
    r"工具.*有哪些",
    r"功能.*有哪些",
    r"what can you do",
    r"what tools",
    r"which tools",
    r"capabilit",
)

_EXPLANATION_PATTERNS = (
    r"介绍一下",
    r"说明一下",
    r"解释一下",
    r"是什么",
    r"工作流",
    r"工作流程",
    r"怎么.*处理",
    r"how does",
    r"what is",
    r"explain",
    r"describe",
)

_VALIDATION_PATTERNS = (
    r"跑.*测试",
    r"运行.*测试",
    r"执行.*测试",
    r"验证",
    r"验收",
    r"回归",
    r"lint",
    r"ruff",
    r"pytest",
    r"compileall",
    r"run tests?",
    r"check tests?",
)

_DEBUGGING_PATTERNS = (
    r"debug",
    r"调试",
    r"报错",
    r"失败",
    r"错误",
    r"哪里.*问题",
    r"为什么.*不",
    r"修.*失败",
)

_IMPLEMENTATION_PATTERNS = (
    r"实现",
    r"添加",
    r"新增",
    r"修改",
    r"修复",
    r"删除",
    r"移除",
    r"重构",
    r"改成",
    r"开始执行",
    r"进行修改",
    r"\bfix\b",
    r"\bimplement\b",
    r"\badd\b",
    r"\bedit\b",
    r"\bremove\b",
    r"\bdelete\b",
    r"\brefactor\b",
)

_INSPECTION_PATTERNS = (
    r"检查",
    r"查看",
    r"看看",
    r"搜索",
    r"查找",
    r"读取",
    r"分析.*项目",
    r"inspect",
    r"search",
    r"read",
)

_EXPLICIT_ACTION_PATTERNS = (
    *_VALIDATION_PATTERNS,
    *_DEBUGGING_PATTERNS,
    *_IMPLEMENTATION_PATTERNS,
    r"检查项目",
    r"查看项目",
    r"查找文件",
    r"搜索文件",
    r"读取文件",
    r"看看代码",
    r"inspect workspace",
    r"search files?",
    r"read files?",
)

_WORKSPACE_CONTEXT_PATTERNS = (
    r"[\\/]",
    r"\.(py|md|toml|json|yaml|yml|txt|ts|tsx|js|jsx|css|html|rs|go|java|cpp|c|h)\b",
    r"这个文件",
    r"该文件",
    r"这个模块",
    r"该模块",
    r"这段代码",
    r"这个函数",
    r"这个类",
    r"当前项目",
    r"项目里",
    r"仓库里",
    r"代码里",
    r"\bsrc\b",
    r"\btests?\b",
    r"\brepo\b",
    r"\brepository\b",
    r"\bthis file\b",
    r"\bthis module\b",
    r"\bthis class\b",
    r"\bthis function\b",
)


@dataclass(frozen=True)
class RunPolicy:
    intent: TaskIntent
    max_steps: int
    allow_tools: bool
    allow_validation_tools: bool
    direct_answer: bool = False
    tool_budget: int | None = None
    reason: str = ""

    def allows_tool(
        self,
        command_name: str,
        *,
        file_changes_made: bool = False,
        tool_calls_used: int = 0,
    ) -> bool:
        if not self.allow_tools:
            return False
        if self.tool_budget is not None and tool_calls_used >= self.tool_budget:
            return False
        if command_name in VALIDATION_TOOLS:
            return self.allow_validation_tools or file_changes_made
        return True

    def denial_reason(
        self,
        command_name: str,
        *,
        file_changes_made: bool = False,
        tool_calls_used: int = 0,
    ) -> str:
        if not self.allow_tools:
            return f"Tools are disabled for {self.intent} tasks."
        if self.tool_budget is not None and tool_calls_used >= self.tool_budget:
            return f"Tool budget exhausted for {self.intent} tasks."
        if command_name in VALIDATION_TOOLS and not (
            self.allow_validation_tools or file_changes_made
        ):
            return (
                f"{command_name} is a validation tool. It is allowed only after "
                "file changes, explicit validation requests, or validation/debug tasks."
            )
        return f"{command_name} is not allowed by the current run policy."

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_run_policy(
    task_text: str,
    *,
    default_max_steps: int,
    has_plan: bool = False,
    has_selected_skills: bool = False,
    use_context_v2: bool = False,
) -> RunPolicy:
    """Build a conservative runtime policy from the user-facing task text."""

    if has_plan or has_selected_skills or use_context_v2:
        return RunPolicy(
            intent="implementation",
            max_steps=default_max_steps,
            allow_tools=True,
            allow_validation_tools=True,
            reason="planned_or_skill_run",
        )

    normalized = _normalize(task_text)
    if _matches(normalized, _VALIDATION_PATTERNS):
        return RunPolicy(
            intent="validation",
            max_steps=default_max_steps,
            allow_tools=True,
            allow_validation_tools=True,
            reason="explicit_validation_request",
        )
    if _matches(normalized, _DEBUGGING_PATTERNS):
        return RunPolicy(
            intent="debugging",
            max_steps=default_max_steps,
            allow_tools=True,
            allow_validation_tools=True,
            reason="debugging_request",
        )
    if _matches(normalized, _IMPLEMENTATION_PATTERNS):
        return RunPolicy(
            intent="implementation",
            max_steps=default_max_steps,
            allow_tools=True,
            allow_validation_tools=True,
            reason="implementation_request",
        )
    if (
        _matches(normalized, _CAPABILITY_PATTERNS)
        and not _matches(normalized, _EXPLICIT_ACTION_PATTERNS)
        and not _requires_workspace_context(normalized)
    ):
        return RunPolicy(
            intent="capability",
            max_steps=1,
            allow_tools=False,
            allow_validation_tools=False,
            direct_answer=True,
            tool_budget=0,
            reason="capability_question",
        )
    if (
        _matches(normalized, _EXPLANATION_PATTERNS)
        and not _matches(normalized, _EXPLICIT_ACTION_PATTERNS)
        and not _requires_workspace_context(normalized)
    ):
        return RunPolicy(
            intent="explanation",
            max_steps=1,
            allow_tools=False,
            allow_validation_tools=False,
            direct_answer=True,
            tool_budget=0,
            reason="explanation_question",
        )

    return RunPolicy(
        intent="inspection" if _matches(normalized, _INSPECTION_PATTERNS) else "inspection",
        max_steps=default_max_steps,
        allow_tools=True,
        allow_validation_tools=False,
        reason="default_read_or_inspection_policy",
    )


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _matches(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _requires_workspace_context(text: str) -> bool:
    return _matches(text, _WORKSPACE_CONTEXT_PATTERNS)

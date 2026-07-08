from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from xcode_agent import __version__
from xcode_agent.agent.semantic_compact import build_semantic_turn_summary
from xcode_agent.config import ProductConfigLoader
from xcode_agent.context.tokens import estimate_text_tokens, truncate_text_to_tokens
from xcode_agent.llm import LLMError
from xcode_agent.platform.errors import PlatformError
from xcode_agent.trust import WorkspaceTrustStore

InputFunction = Callable[[str], str]
OutputFunction = Callable[[str], None]
RuntimeBuilder = Callable[..., Any]
PlanningMode = Literal["off", "linear", "dag"]


@dataclass(frozen=True)
class ConversationCompactReport:
    changed: bool
    before_tokens: int
    after_tokens: int
    compacted_turns: int = 0
    kept_turns: int = 0
    summary_tokens: int = 0
    reason: str = ""


@dataclass
class InteractiveSession:
    root: Path
    model_profile: str
    planned: bool = False
    planning_mode: PlanningMode = "off"
    max_steps: int = 8
    last_result: Any | None = None
    last_context_budget_report: dict[str, Any] | None = None
    last_llm_usage_report: dict[str, Any] | None = None
    conversation: list[tuple[str, str]] = field(default_factory=list)
    context_window_tokens: int = 128_000
    max_output_tokens: int | None = None
    reasoning_reserve_tokens: int = 0
    summary_reserve_tokens: int = 20_000
    compact_buffer_tokens: int = 13_000
    provider_error_margin_tokens: int = 10_000
    conversation_summary: str = ""

    def __post_init__(self) -> None:
        if self.planned and self.planning_mode == "off":
            self.planning_mode = "linear"
        elif self.planning_mode != "off":
            self.planned = True

    def set_planning_mode(self, mode: PlanningMode) -> None:
        self.planning_mode = mode
        self.planned = mode != "off"

    @property
    def usable_input_tokens(self) -> int:
        return max(
            8_000,
            self.context_window_tokens
            - (self.max_output_tokens or 0)
            - self.reasoning_reserve_tokens
            - self.summary_reserve_tokens
            - self.compact_buffer_tokens
            - self.provider_error_margin_tokens,
        )

    @property
    def conversation_budget_tokens(self) -> int:
        # Leave room for project context, tool schemas, and the active run.
        return max(4_000, int(self.usable_input_tokens * 0.35))

    def configure_model(self, profile: Any) -> None:
        self.model_profile = profile.name
        self.context_window_tokens = profile.context_window_tokens
        self.max_output_tokens = profile.max_output_tokens
        self.reasoning_reserve_tokens = profile.reasoning_reserve_tokens
        self.summary_reserve_tokens = profile.summary_reserve_tokens
        self.compact_buffer_tokens = profile.compact_buffer_tokens
        self.provider_error_margin_tokens = profile.provider_error_margin_tokens

    def prompt_with_context(self, task: str) -> str:
        if not self.conversation and not self.conversation_summary:
            return task
        instruction = (
            "Continue this interactive coding session. Use the earlier turns only as context."
        )
        current = "Current user request:\n" + task
        available = max(
            0,
            self.conversation_budget_tokens
            - estimate_text_tokens(instruction)
            - estimate_text_tokens(current)
            - 16,
        )
        selected_turns: list[str] = []
        for user, assistant in reversed(self.conversation):
            turn = f"User: {user}\nAssistant: {assistant}"
            tokens = estimate_text_tokens(turn)
            if tokens > available:
                break
            selected_turns.append(turn)
            available -= tokens
        selected_turns.reverse()
        parts = [instruction]
        if self.conversation_summary:
            summary = truncate_text_to_tokens(
                self.conversation_summary,
                min(available, max(2_000, int(self.conversation_budget_tokens * 0.15))),
            )
            if summary:
                parts.append("Earlier session summary:\n" + summary)
        parts.extend(selected_turns)
        parts.append(current)
        return truncate_text_to_tokens("\n\n".join(parts), self.conversation_budget_tokens)

    def remember(self, task: str, answer: str) -> None:
        self.conversation.append((task, answer))
        self._compact_conversation_if_needed()

    def context_report(self) -> dict[str, int | float]:
        used = self._conversation_token_usage()
        return {
            "context_window_tokens": self.context_window_tokens,
            "max_output_tokens": self.max_output_tokens or 0,
            "reasoning_reserve_tokens": self.reasoning_reserve_tokens,
            "summary_reserve_tokens": self.summary_reserve_tokens,
            "compact_buffer_tokens": self.compact_buffer_tokens,
            "provider_error_margin_tokens": self.provider_error_margin_tokens,
            "usable_input_tokens": self.usable_input_tokens,
            "conversation_budget_tokens": self.conversation_budget_tokens,
            "conversation_tokens": used,
            "conversation_percentage": round(
                used / self.conversation_budget_tokens * 100, 1
            ),
            "last_context_budget_report": self.last_context_budget_report or {},
            "last_llm_usage_report": self.last_llm_usage_report or {},
        }

    def compact_conversation(self, *, keep_recent_turns: int = 2) -> ConversationCompactReport:
        keep_recent_turns = max(0, keep_recent_turns)
        if not self.conversation:
            used = self._conversation_token_usage()
            reason = (
                "Conversation is already compacted into a summary."
                if self.conversation_summary
                else "No conversation turns to compact."
            )
            return ConversationCompactReport(
                changed=False,
                before_tokens=used,
                after_tokens=used,
                summary_tokens=estimate_text_tokens(self.conversation_summary),
                reason=reason,
            )
        if len(self.conversation) <= keep_recent_turns:
            used = self._conversation_token_usage()
            return ConversationCompactReport(
                changed=False,
                before_tokens=used,
                after_tokens=used,
                kept_turns=len(self.conversation),
                summary_tokens=estimate_text_tokens(self.conversation_summary),
                reason=(
                    f"Only {len(self.conversation)} recent turn(s) available; "
                    "nothing older to compact."
                ),
            )
        return self._compact_conversation_turns(
            len(self.conversation) - keep_recent_turns,
            rollback_if_larger=True,
        )

    def _compact_conversation_if_needed(self) -> None:
        if len(self.conversation) < 4:
            return
        report = self.context_report()
        if int(report["conversation_tokens"]) <= self.conversation_budget_tokens:
            return
        compact_count = max(1, len(self.conversation) // 2)
        self._compact_conversation_turns(compact_count, rollback_if_larger=False)

    def _compact_conversation_turns(
        self,
        compact_count: int,
        *,
        rollback_if_larger: bool,
    ) -> ConversationCompactReport:
        compact_count = max(0, min(compact_count, len(self.conversation)))
        before_tokens = self._conversation_token_usage()
        if compact_count == 0:
            return ConversationCompactReport(
                changed=False,
                before_tokens=before_tokens,
                after_tokens=before_tokens,
                kept_turns=len(self.conversation),
                summary_tokens=estimate_text_tokens(self.conversation_summary),
                reason="No conversation turns selected for compaction.",
            )

        original_summary = self.conversation_summary
        original_conversation = list(self.conversation)
        old = self.conversation[:compact_count]
        recent = self.conversation[compact_count:]
        summary_budget = self._conversation_summary_budget()
        self.conversation_summary = truncate_text_to_tokens(
            build_semantic_turn_summary(
                old,
                previous_summary=self.conversation_summary,
                max_tokens=summary_budget,
            ),
            summary_budget,
        )
        self.conversation = recent
        after_tokens = self._conversation_token_usage()
        if rollback_if_larger and after_tokens >= before_tokens:
            self.conversation_summary = original_summary
            self.conversation = original_conversation
            return ConversationCompactReport(
                changed=False,
                before_tokens=before_tokens,
                after_tokens=before_tokens,
                kept_turns=len(self.conversation),
                summary_tokens=estimate_text_tokens(self.conversation_summary),
                reason="Conversation is already compact enough.",
            )
        return ConversationCompactReport(
            changed=True,
            before_tokens=before_tokens,
            after_tokens=after_tokens,
            compacted_turns=len(old),
            kept_turns=len(recent),
            summary_tokens=estimate_text_tokens(self.conversation_summary),
        )

    def _conversation_text(self) -> str:
        return self.conversation_summary + "\n".join(
            f"User: {user}\nAssistant: {assistant}" for user, assistant in self.conversation
        )

    def _conversation_token_usage(self) -> int:
        content = self._conversation_text()
        return estimate_text_tokens(content) if content else 0

    def _conversation_summary_budget(self) -> int:
        return max(2_000, int(self.conversation_budget_tokens * 0.15))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xcode",
        description="Start an interactive Xcode Agent session.",
    )
    parser.add_argument("--root", default=".", help="Workspace to open (default: current folder)")
    parser.add_argument("--model", default=None, help="Model profile for this session")
    parser.add_argument("--plan", action="store_true", help="Plan tasks before running them")
    parser.add_argument("--max-steps", type=int, default=8, help="Maximum agent steps per task")
    parser.add_argument(
        "--classic",
        action="store_true",
        help="Use the classic line-oriented interface instead of the TUI",
    )
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.classic:
        from xcode_agent.tui import run_tui

        return run_tui(
            root=args.root,
            model_profile=args.model,
            planned=args.plan,
            max_steps=args.max_steps,
        )
    return run_interactive(
        root=args.root,
        model_profile=args.model,
        planned=args.plan,
        max_steps=args.max_steps,
    )


def run_interactive(
    *,
    root: str | Path = ".",
    model_profile: str | None = None,
    planned: bool = False,
    max_steps: int = 8,
    input_fn: InputFunction = input,
    output_fn: OutputFunction = print,
    trust_store: WorkspaceTrustStore | None = None,
    runtime_builder: RuntimeBuilder | None = None,
) -> int:
    workspace = Path(root).expanduser().resolve()
    if not workspace.is_dir():
        output_fn(f"Error: workspace does not exist or is not a directory: {workspace}")
        return 2
    if max_steps < 1:
        output_fn("Error: --max-steps must be at least 1.")
        return 2

    store = trust_store or WorkspaceTrustStore()
    if not store.is_trusted(workspace):
        if not _confirm_workspace_trust(workspace, input_fn=input_fn, output_fn=output_fn):
            output_fn("Workspace was not trusted. Exiting.")
            return 1
        try:
            store.trust(workspace)
        except OSError as exc:
            output_fn(f"Error: could not save workspace trust: {exc}")
            return 2

    loader = ProductConfigLoader(workspace)
    selected = model_profile or loader.load_platform_config().model_profile or "default"
    try:
        profile = loader.require_model_profile(selected)
    except PlatformError as exc:
        output_fn(f"Error: {exc}")
        output_fn("Use `xcode-agent model --root . list` to see available profiles.")
        return 2

    session = InteractiveSession(
        root=workspace,
        model_profile=profile.name,
        planned=planned,
        max_steps=max_steps,
        context_window_tokens=profile.context_window_tokens,
        max_output_tokens=profile.max_output_tokens,
        reasoning_reserve_tokens=profile.reasoning_reserve_tokens,
        summary_reserve_tokens=profile.summary_reserve_tokens,
        compact_buffer_tokens=profile.compact_buffer_tokens,
        provider_error_margin_tokens=profile.provider_error_margin_tokens,
    )
    output_fn("")
    output_fn(f"Xcode Agent {__version__}")
    output_fn(f"Workspace: {workspace}")
    output_fn(f"Model: {profile.name} ({profile.model})")
    output_fn("Type a task, or /help for commands.")

    while True:
        try:
            line = input_fn("xcode> ").strip()
        except (EOFError, KeyboardInterrupt):
            output_fn("")
            output_fn("Goodbye.")
            return 0
        if not line:
            continue
        if line.startswith("/"):
            should_exit = _handle_command(
                line,
                session=session,
                loader=loader,
                output_fn=output_fn,
            )
            if should_exit:
                return 0
            continue
        _run_task(
            line,
            session=session,
            output_fn=output_fn,
            runtime_builder=runtime_builder,
        )


def _confirm_workspace_trust(
    workspace: Path,
    *,
    input_fn: InputFunction,
    output_fn: OutputFunction,
) -> bool:
    output_fn("Accessing workspace:")
    output_fn("")
    output_fn(str(workspace))
    output_fn("")
    output_fn("Safety check: Is this a project you created or one you trust?")
    output_fn("Xcode Agent can read, edit, and execute files in this folder.")
    output_fn("")
    output_fn("1. Yes, I trust this folder")
    output_fn("2. No, exit")
    output_fn("")
    try:
        answer = input_fn("Choose [1/2]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        output_fn("")
        return False
    return answer in {"1", "y", "yes"}


def _handle_command(
    line: str,
    *,
    session: InteractiveSession,
    loader: ProductConfigLoader,
    output_fn: OutputFunction,
) -> bool:
    command, _, argument = line.partition(" ")
    command = command.lower()
    argument = argument.strip()
    if command in {"/exit", "/quit"}:
        output_fn("Goodbye.")
        return True
    if command == "/help":
        output_fn(
            "Commands: /model [list|NAME], /context, /compact, /plan [off|linear|dag|on], "
            "/status, /clear, /help, /exit"
        )
        return False
    if command == "/compact":
        report = session.compact_conversation()
        _show_compact_report(report, output_fn)
        return False
    if command == "/clear":
        session.conversation.clear()
        session.conversation_summary = ""
        session.last_result = None
        session.last_context_budget_report = None
        session.last_llm_usage_report = None
        output_fn("Session context cleared.")
        return False
    if command == "/status":
        _show_status(session, output_fn)
        return False
    if command == "/context":
        report = session.context_report()
        output_fn(
            "Context: "
            f"{report['conversation_tokens']:,} / "
            f"{report['conversation_budget_tokens']:,} conversation tokens "
            f"({report['conversation_percentage']}%), "
            f"safe input {report['usable_input_tokens']:,}, "
            f"model window {report['context_window_tokens']:,}."
        )
        _show_last_context_details(report, output_fn)
        return False
    if command == "/plan":
        mode = _parse_planning_mode(argument)
        if mode is not None:
            session.set_planning_mode(mode)
            output_fn(f"Planning: {session.planning_mode}")
        elif not argument:
            output_fn(f"Planning: {session.planning_mode}")
        else:
            output_fn("Usage: /plan [off|linear|dag|on]")
        return False
    if command == "/model":
        _handle_model_command(argument, session=session, loader=loader, output_fn=output_fn)
        return False
    output_fn(f"Unknown command: {command}. Type /help for commands.")
    return False


def _handle_model_command(
    argument: str,
    *,
    session: InteractiveSession,
    loader: ProductConfigLoader,
    output_fn: OutputFunction,
) -> None:
    if not argument:
        profile = loader.require_model_profile(session.model_profile)
        output_fn(f"Model: {profile.name} ({profile.model})")
        return
    if argument.lower() == "list":
        for profile in loader.list_model_profiles():
            marker = "*" if profile.name == session.model_profile else " "
            output_fn(f"{marker} {profile.name}: {profile.model} [{profile.provider}]")
        return
    try:
        profile = loader.require_model_profile(argument)
    except PlatformError as exc:
        output_fn(f"Error: {exc}")
        return
    session.model_profile = profile.name
    session.configure_model(profile)
    output_fn(f"Model switched to {profile.name} ({profile.model}).")


def _parse_planning_mode(argument: str) -> PlanningMode | None:
    normalized = argument.strip().lower()
    if normalized == "on":
        return "linear"
    if normalized in {"off", "linear", "dag"}:
        return normalized  # type: ignore[return-value]
    return None


def _show_status(session: InteractiveSession, output_fn: OutputFunction) -> None:
    output_fn(f"Workspace: {session.root}")
    output_fn(f"Model profile: {session.model_profile}")
    output_fn(f"Planning: {session.planning_mode}")
    if session.last_result is None:
        output_fn("Last run: none")
        return
    output_fn(
        f"Last run: {session.last_result.run_id} "
        f"({session.last_result.status}, {len(session.last_result.steps)} steps)"
    )


def _run_task(
    task: str,
    *,
    session: InteractiveSession,
    output_fn: OutputFunction,
    runtime_builder: RuntimeBuilder | None,
) -> None:
    if runtime_builder is None:
        from xcode_agent.cli import build_agent_runtime

        runtime_builder = build_agent_runtime
    try:
        from xcode_agent.cli import project_event_stream

        runtime = runtime_builder(
            root=session.root,
            event_stream=project_event_stream(session.root, ensure_layout=True),
            model_profile=session.model_profile,
            max_steps=session.max_steps,
        )
        prompt = session.prompt_with_context(task)
        if session.planning_mode == "dag":
            result = runtime.run_planned_dag(prompt, workspace=session.root, cwd=session.root)
        elif session.planning_mode == "linear":
            result = runtime.run_planned(prompt, workspace=session.root, cwd=session.root)
        else:
            result = runtime.run(prompt, workspace=session.root, cwd=session.root)
    except KeyboardInterrupt:
        output_fn("")
        output_fn("Task interrupted. The interactive session is still open.")
        return
    except (LLMError, PlatformError, OSError, ValueError) as exc:
        error_code = getattr(exc, "error_code", type(exc).__name__)
        output_fn(f"Error [{error_code}]: {exc}")
        return
    session.last_result = result
    session.last_context_budget_report = result.metadata.get("context_budget_report")
    session.last_llm_usage_report = result.metadata.get("llm_usage_report")
    answer = result.final_message.strip() or "(No final message.)"
    session.remember(task, answer)
    output_fn("")
    output_fn(answer)
    output_fn(f"[{result.status}] run {result.run_id} | {len(result.steps)} steps")


def _show_last_context_details(
    report: dict[str, Any],
    output_fn: OutputFunction,
) -> None:
    llm_report = report.get("last_llm_usage_report") or {}
    context_report = report.get("last_context_budget_report") or {}
    if context_report:
        used = context_report.get("used_tokens")
        max_tokens = context_report.get("max_tokens")
        if used is not None and max_tokens is not None:
            output_fn(f"Project context: {used:,} / {max_tokens:,} tokens")
    if not llm_report:
        output_fn("Last LLM request: none")
        return
    prompt = llm_report.get("prompt_estimate") or {}
    role_tokens = prompt.get("role_tokens") or {}
    estimated = llm_report.get("estimated_prompt_tokens")
    actual = llm_report.get("actual_prompt_tokens")
    ratio = llm_report.get("estimate_ratio")
    remaining = prompt.get("prompt_budget_remaining_tokens")
    output_fn(
        "Last prompt estimate: "
        f"{estimated:,} tokens"
        + (f", actual {actual:,}" if actual is not None else "")
        + (f", ratio {ratio}" if ratio is not None else "")
        + (f", remaining {remaining:,}" if remaining is not None else "")
    )
    output_fn(
        "Prompt parts: "
        f"system {int(role_tokens.get('system') or 0):,}, "
        f"user {int(role_tokens.get('user') or 0):,}, "
        f"assistant {int(role_tokens.get('assistant') or 0):,}, "
        f"tool {int(role_tokens.get('tool') or 0):,}, "
        f"schemas {int(prompt.get('tool_schema_tokens') or 0):,}"
    )


def _show_compact_report(
    report: ConversationCompactReport,
    output_fn: OutputFunction,
) -> None:
    if not report.changed:
        output_fn(f"Nothing to compact: {report.reason}")
        return
    output_fn(
        "Compacted conversation: "
        f"{report.before_tokens:,} -> {report.after_tokens:,} tokens. "
        f"Compacted {report.compacted_turns} turn(s), kept {report.kept_turns} recent turn(s)."
    )
    output_fn(f"Summary: {report.summary_tokens:,} tokens.")


if __name__ == "__main__":
    raise SystemExit(main())

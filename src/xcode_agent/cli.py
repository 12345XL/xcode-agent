from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from xcode_agent import __version__
from xcode_agent.agent import AgentRuntime, AgentTask, CheckpointStore
from xcode_agent.approval import (
    ApprovalError,
    approve_request,
    deny_request,
    list_approvals,
    review_patch,
    show_approval,
)
from xcode_agent.cleanup import CleanupExecutor, StateUsage
from xcode_agent.commands import build_command_registry
from xcode_agent.config import ProductConfigLoader
from xcode_agent.context.assembler import ContextAssembler
from xcode_agent.context.assembler_v2 import ContextAssemblerV2
from xcode_agent.context.budget import ContextBudget
from xcode_agent.core.event_stream import EventStream
from xcode_agent.core.ids import new_id
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.evals import EvalCase, EvalReporter, EvalRunner, EvalSuite
from xcode_agent.events import EventBus, EventStreamSink
from xcode_agent.external_tools.mcp_config import update_workspace_mcp_server_enabled
from xcode_agent.external_tools.mcp_lifecycle import MCPManager
from xcode_agent.llm import (
    LLMError,
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMClient,
    SecretResolver,
)
from xcode_agent.llm.runtime import resolve_llm
from xcode_agent.locks import LockStore
from xcode_agent.observability import CheckpointInspector, TimelineBuilder, TraceExplorer
from xcode_agent.planning import LLMPlanner, PlanRequest
from xcode_agent.platform.errors import PlatformError
from xcode_agent.recovery.errors import RecoveryError
from xcode_agent.recovery.recovery_manager import RecoveryManager
from xcode_agent.reports import RunReportBuilder, RunReportExporter
from xcode_agent.skills import default_skill_registry
from xcode_agent.state import StateDoctor, StateExporter, StateRepair
from xcode_agent.storage.trace_store import TraceStore
from xcode_agent.workspace.manager import WorkspaceManager
from xcode_agent.workspace.workspace import Workspace


def print_json(obj: object) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    try:
        print(text)
    except UnicodeEncodeError:
        print(json.dumps(obj, ensure_ascii=True, indent=2))


def command_payload(result) -> dict[str, object]:
    return {"ok": result.ok, "content": result.content, "metadata": result.metadata}


def project_event_stream(root: Path, ensure_layout: bool = False) -> EventStream | None:
    if not root.exists():
        return None
    ws = Workspace.load(root)
    if ensure_layout:
        ws.layout.ensure()
    if not ws.layout.traces_dir.exists():
        return None
    return TraceStore(ws.layout.traces_dir).open_stream()


def build_runtime(
    event_stream: EventStream | None = None,
    *,
    root: str | Path = ".",
    mcp_manager: MCPManager | None = None,
) -> SessionRuntime:
    sinks = [EventStreamSink(event_stream)] if event_stream is not None else None
    return SessionRuntime(
        build_command_registry(root, mcp_manager=mcp_manager),
        event_bus=EventBus(sinks=sinks),
    )


def build_agent_runtime(
    *,
    root: str | Path = ".",
    event_stream: EventStream | None = None,
    llm: str | None = None,
    model_profile: str | None = None,
    fake_responses: list[str] | None = None,
    max_steps: int = 8,
    mcp_manager: MCPManager | None = None,
) -> AgentRuntime:
    resolved = resolve_llm(
        root,
        profile_name=model_profile,
        legacy_backend=llm,
        fake_responses=fake_responses,
    )
    profile = resolved.profile
    context_budget = ContextBudget.for_model(
        context_window_tokens=profile.context_window_tokens,
        max_output_tokens=profile.max_output_tokens,
        reasoning_reserve_tokens=profile.reasoning_reserve_tokens,
        summary_reserve_tokens=profile.summary_reserve_tokens,
        compact_buffer_tokens=profile.compact_buffer_tokens,
        provider_error_margin_tokens=profile.provider_error_margin_tokens,
    )
    return AgentRuntime(
        llm_client=resolved.client,
        session_runtime=build_runtime(event_stream, root=root, mcp_manager=mcp_manager),
        context_assembler=ContextAssembler(context_budget),
        context_assembler_v2=ContextAssemblerV2(budget=context_budget),
        max_steps=max_steps,
        model=profile.model,
        model_profile=profile.name,
        context_budget=context_budget,
        history_max_tokens=profile.usable_input_tokens,
        max_output_tokens=profile.max_output_tokens,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xcode-agent",
        description="xcode-agent open source MVP CLI",
    )
    parser.add_argument("--version", action="store_true", help="Show version")
    sub = parser.add_subparsers(dest="command")

    doctor_parser = sub.add_parser("doctor", help="Check environment")
    doctor_parser.add_argument("--strict", action="store_true", help="Run strict first-run checks")
    doctor_parser.add_argument("--root", default=".", help="Workspace root for strict checks")
    doctor_parser.add_argument("--state", action="store_true", help="Check state integrity")
    doctor_parser.add_argument("--security", action="store_true", help="Check security assumptions")
    doctor_parser.add_argument("--locks", action="store_true", help="Check workspace locks")
    doctor_parser.add_argument("--usage", action="store_true", help="Show state usage")
    doctor_parser.add_argument("--json", action="store_true", help="Output JSON diagnostics")

    init_parser = sub.add_parser("init", help="Initialize workspace")
    init_parser.add_argument("root", nargs="?", default=".")
    init_parser.add_argument(
        "--force",
        action="store_true",
        help="Refresh generated templates safely",
    )

    workspace_parser = sub.add_parser("workspace", help="Workspace commands")
    workspace_sub = workspace_parser.add_subparsers(dest="workspace_command")
    workspace_info = workspace_sub.add_parser("info", help="Show workspace info")
    workspace_info.add_argument("root", nargs="?", default=".")
    workspace_register = workspace_sub.add_parser("register", help="Register a workspace")
    workspace_register.add_argument("path")
    workspace_register.add_argument("--root", default=".", help="Registry workspace root")
    workspace_list = workspace_sub.add_parser("list", help="List registered workspaces")
    workspace_list.add_argument("--root", default=".", help="Registry workspace root")
    workspace_inspect = workspace_sub.add_parser("inspect", help="Inspect registered workspace")
    workspace_inspect.add_argument("workspace_id")
    workspace_inspect.add_argument("--root", default=".", help="Registry workspace root")
    workspace_cleanup = workspace_sub.add_parser("cleanup", help="Cleanup workspace state")
    workspace_cleanup.add_argument("workspace_id")
    workspace_cleanup.add_argument("--root", default=".", help="Registry workspace root")
    workspace_cleanup.add_argument("--dry-run", action="store_true", default=True)

    tool_parser = sub.add_parser("tool", help="Tool commands")
    tool_sub = tool_parser.add_subparsers(dest="tool_command")
    tool_sub.add_parser("list", help="List tools")

    model_parser = sub.add_parser("model", help="Model profile commands")
    model_parser.add_argument("--root", default=".", help="Workspace root")
    model_sub = model_parser.add_subparsers(dest="model_command")
    model_sub.add_parser("list", help="List model profiles")
    model_check = model_sub.add_parser("check", help="Check model profile configuration")
    model_check.add_argument("profile", nargs="?", default="default")
    model_check.add_argument("--live", action="store_true", help="Send a live provider request")

    run_parser = sub.add_parser("run", help="Run report and recovery commands")
    run_sub = run_parser.add_subparsers(dest="run_command")
    run_list = run_sub.add_parser("list", help="List agent runs")
    run_list.add_argument("--root", default=".", help="Workspace root")
    run_list.add_argument("--status", default=None, help="Filter by run status")
    run_status = run_sub.add_parser("status", help="Show run status")
    run_status.add_argument("run_id")
    run_status.add_argument("--root", default=".", help="Workspace root")
    run_report = run_sub.add_parser("report", help="Show run report")
    run_report.add_argument("run_id")
    run_report.add_argument("--root", default=".", help="Workspace root")
    run_report.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Report output format",
    )
    run_export = run_sub.add_parser("export", help="Export run report")
    run_export.add_argument("run_id")
    run_export.add_argument("--root", default=".", help="Workspace root")
    run_export.add_argument("--output", required=True)
    run_export.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default=None,
        help="Override output format",
    )
    run_resume = run_sub.add_parser("resume", help="Resume an interrupted run safely")
    run_resume.add_argument("run_id")
    run_resume.add_argument("--root", default=".", help="Workspace root")
    run_abandon = run_sub.add_parser("abandon", help="Abandon an interrupted run")
    run_abandon.add_argument("run_id")
    run_abandon.add_argument("--root", default=".", help="Workspace root")
    run_abandon.add_argument("--reason", default=None)

    state_parser = sub.add_parser("state", help="State diagnostics and repair commands")
    state_sub = state_parser.add_subparsers(dest="state_command")
    state_doctor = state_sub.add_parser("doctor", help="Check state integrity")
    state_doctor.add_argument("--root", default=".", help="Workspace root")
    state_doctor.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    state_repair = state_sub.add_parser("repair", help="Repair corrupted state safely")
    state_repair.add_argument("--root", default=".", help="Workspace root")
    state_repair.add_argument("--dry-run", action="store_true", default=True)
    state_repair.add_argument("--apply", action="store_false", dest="dry_run")
    state_export = state_sub.add_parser("export", help="Export redacted state bundle")
    state_export.add_argument("--root", default=".", help="Workspace root")
    state_export.add_argument("--output", required=True)
    state_sub.add_parser("usage", help="Show state disk usage").add_argument(
        "--root",
        default=".",
        help="Workspace root",
    )
    state_cleanup = state_sub.add_parser("cleanup", help="Clean retained state")
    state_cleanup.add_argument("--root", default=".", help="Workspace root")
    state_cleanup.add_argument("--older-than", default="30d")
    state_cleanup.add_argument("--dry-run", action="store_true", default=True)
    state_cleanup.add_argument("--apply", action="store_false", dest="dry_run")
    state_cleanup.add_argument("--include-interrupted", action="store_true")

    lock_parser = sub.add_parser("lock", help="Workspace lock commands")
    lock_sub = lock_parser.add_subparsers(dest="lock_command")
    lock_status = lock_sub.add_parser("status", help="Show lock status")
    lock_status.add_argument("--root", default=".", help="Workspace root")
    lock_status.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    lock_release = lock_sub.add_parser("release", help="Release stale locks")
    lock_release.add_argument("--root", default=".", help="Workspace root")
    lock_release.add_argument("--stale", action="store_true", required=True)

    config_parser = sub.add_parser("config", help="Configuration commands")
    config_parser.add_argument("--root", default=".", help="Workspace root")
    config_sub = config_parser.add_subparsers(dest="config_command")
    config_sub.add_parser("show", help="Show effective configuration")
    config_sub.add_parser("validate", help="Validate configuration")

    mcp_parser = sub.add_parser("mcp", help="MCP server and tool commands")
    mcp_parser.add_argument("--root", default=".", help="Workspace root")
    mcp_sub = mcp_parser.add_subparsers(dest="mcp_command")
    mcp_list = mcp_sub.add_parser("list", help="List configured MCP servers")
    mcp_list.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_status = mcp_sub.add_parser("status", help="Show MCP lifecycle status")
    mcp_status.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_tools = mcp_sub.add_parser("tools", help="List discovered MCP tools")
    mcp_tools.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_tools.add_argument("--server", default=None, help="Filter by server")
    mcp_check = mcp_sub.add_parser("check", help="Connect and check MCP servers")
    mcp_check.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_check.add_argument("--server", default=None, help="Check one server")
    mcp_enable = mcp_sub.add_parser("enable", help="Enable one MCP server")
    mcp_enable.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_enable.add_argument("server")
    mcp_disable = mcp_sub.add_parser("disable", help="Disable one MCP server")
    mcp_disable.add_argument("--root", default=argparse.SUPPRESS, help="Workspace root")
    mcp_disable.add_argument("server")

    patch_parser = sub.add_parser("patch", help="Patch commands")
    patch_parser.add_argument("--root", default=".", help="Workspace root")
    patch_sub = patch_parser.add_subparsers(dest="patch_command")
    patch_create = patch_sub.add_parser("create", help="Create patch")
    patch_create.add_argument("path")
    patch_create.add_argument("--content-file", required=True)
    patch_preview = patch_sub.add_parser("preview", help="Preview patch")
    patch_preview.add_argument("patch_id")
    patch_apply = patch_sub.add_parser("apply", help="Apply patch")
    patch_apply.add_argument("patch_id")
    patch_rollback = patch_sub.add_parser("rollback", help="Rollback patch")
    patch_rollback.add_argument("patch_id")
    patch_review = patch_sub.add_parser("review", help="Review patch diff and approval status")
    patch_review.add_argument("patch_id")

    approval_parser = sub.add_parser("approval", help="Approval commands")
    approval_parser.add_argument("--root", default=".", help="Workspace root")
    approval_sub = approval_parser.add_subparsers(dest="approval_command")
    approval_list = approval_sub.add_parser("list", help="List pending approvals")
    approval_list.add_argument("--all", action="store_true", help="Include decided approvals")
    approval_show = approval_sub.add_parser("show", help="Show an approval request")
    approval_show.add_argument("approval_id")
    approval_approve = approval_sub.add_parser("approve", help="Approve a request")
    approval_approve.add_argument("approval_id")
    approval_approve.add_argument("--reason", default=None)
    approval_approve.add_argument(
        "--apply",
        action="store_true",
        help="Apply the associated patch through SessionRuntime",
    )
    approval_deny = approval_sub.add_parser("deny", help="Deny a request")
    approval_deny.add_argument("approval_id")
    approval_deny.add_argument("--reason", default=None)

    agent_parser = sub.add_parser("agent", help="Agent runtime commands")
    agent_sub = agent_parser.add_subparsers(dest="agent_command")
    agent_plan = agent_sub.add_parser("plan", help="Create a task plan")
    agent_plan.add_argument("task")
    agent_plan.add_argument("--root", default=".", help="Workspace root")
    agent_plan.add_argument("--model", default=None, help="Model profile name")
    agent_plan.add_argument(
        "--fake-response",
        action="append",
        default=[],
        help="Explicit scripted response for fake-profile tests",
    )
    agent_run = agent_sub.add_parser("run", help="Run the single-agent runtime")
    agent_run.add_argument("task")
    agent_run.add_argument("--root", default=".", help="Workspace root")
    agent_run.add_argument("--max-steps", type=int, default=8)
    agent_run.add_argument("--plan", action="store_true", help="Generate and use a Phase D plan")
    agent_run.add_argument(
        "--llm",
        choices=["fake", "openai-compatible"],
        default=None,
        help="Deprecated backend selector; model profiles are preferred",
    )
    agent_run.add_argument(
        "--model",
        default=None,
        help="Phase F model profile name, for example fake or default",
    )
    agent_run.add_argument(
        "--fake-response",
        action="append",
        default=[],
        help="Preset FakeLLMClient response JSON; may be provided multiple times",
    )
    agent_run.add_argument(
        "--format",
        choices=["json", "text", "markdown"],
        default="json",
        help="Output format for the completed run",
    )

    sub.add_parser("version", help="Show version")
    agent_status = agent_sub.add_parser("status", help="Show latest checkpoint for a run")
    agent_status.add_argument("run_id")
    agent_status.add_argument("--root", default=".", help="Workspace root")
    agent_skills = agent_sub.add_parser("skills", help="List or show Phase D skills")
    agent_skills_sub = agent_skills.add_subparsers(dest="skill_command")
    agent_skills_show = agent_skills_sub.add_parser("show", help="Show one skill")
    agent_skills_show.add_argument("skill_name")

    slash_fix = sub.add_parser("/fix", help="Alias for agent run")
    slash_fix.add_argument("task")
    slash_fix.add_argument("--root", default=".", help="Workspace root")
    slash_fix.add_argument("--max-steps", type=int, default=8)
    slash_status = sub.add_parser("/status", help="Alias for agent status")
    slash_status.add_argument("run_id")
    slash_status.add_argument("--root", default=".", help="Workspace root")
    slash_test = sub.add_parser("/test", help="Ask the agent to run validation")
    slash_test.add_argument("--root", default=".", help="Workspace root")
    slash_test.add_argument("--max-steps", type=int, default=8)

    eval_parser = sub.add_parser("eval", help="Evaluation harness")
    eval_parser.add_argument("--root", default=".", help="Workspace root")
    eval_sub = eval_parser.add_subparsers(dest="eval_command")
    eval_run = eval_sub.add_parser("run", help="Run eval suite")
    eval_run.add_argument("suite_path")
    eval_run.add_argument("--model", default=None, help="Model profile name")
    eval_run.add_argument(
        "--fake-response",
        action="append",
        default=[],
        help="Explicit scripted response for fake-profile tests",
    )
    eval_report = eval_sub.add_parser("report", help="Show eval report")
    eval_report.add_argument("eval_run_id")

    trace_parser = sub.add_parser("trace", help="Trace explorer")
    trace_parser.add_argument("--root", default=".", help="Workspace root")
    trace_sub = trace_parser.add_subparsers(dest="trace_command")
    trace_sub.add_parser("list", help="List traces")
    trace_show = trace_sub.add_parser("show", help="Show trace events")
    trace_show.add_argument("trace_id")
    trace_timeline = trace_sub.add_parser("timeline", help="Show trace timeline")
    trace_timeline.add_argument("trace_id")
    trace_cleanup = trace_sub.add_parser("cleanup", help="Clean old traces")
    trace_cleanup.add_argument("--older-than", default="30d")
    trace_cleanup.add_argument("--dry-run", action="store_true", default=True)
    trace_cleanup.add_argument("--apply", action="store_false", dest="dry_run")

    checkpoint_parser = sub.add_parser("checkpoint", help="Checkpoint inspector")
    checkpoint_parser.add_argument("--root", default=".", help="Workspace root")
    checkpoint_sub = checkpoint_parser.add_subparsers(dest="checkpoint_command")
    checkpoint_inspect = checkpoint_sub.add_parser("inspect", help="Inspect latest checkpoint")
    checkpoint_inspect.add_argument("run_id")
    checkpoint_cleanup = checkpoint_sub.add_parser("cleanup", help="Clean old checkpoints")
    checkpoint_cleanup.add_argument("--older-than", default="30d")
    checkpoint_cleanup.add_argument("--dry-run", action="store_true", default=True)
    checkpoint_cleanup.add_argument("--apply", action="store_false", dest="dry_run")
    checkpoint_cleanup.add_argument("--include-interrupted", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"xcode-agent {__version__}")
        return

    if args.command == "version":
        print(f"xcode-agent {__version__}")
        return

    if args.command == "doctor":
        print_json(
            build_runtime()
            .run(
                "doctor",
                {
                    "strict": args.strict,
                    "root": args.root,
                    "state": args.state,
                    "security": args.security,
                    "locks": args.locks,
                    "usage": args.usage,
                    "json": args.json,
                },
                workspace=args.root,
                cwd=args.root,
            )
            .content
        )
        return

    if args.command == "init":
        root = Path(args.root)
        stream = project_event_stream(root, ensure_layout=True)
        result = build_runtime(stream).run(
            "init",
            {"root": root, "force": args.force},
            workspace=root,
            cwd=root,
        )
        print_json(command_payload(result))
        return

    if args.command == "workspace" and args.workspace_command == "info":
        root = Path(args.root)
        result = build_runtime(project_event_stream(root)).run(
            "workspace.info",
            {"root": root},
            workspace=root,
            cwd=root,
        )
        print_json(command_payload(result))
        return
    if args.command == "workspace" and args.workspace_command == "register":
        manager = WorkspaceManager.for_root(args.root)
        record = manager.register(args.path)
        print_json({"ok": True, "content": record.to_dict()})
        return
    if args.command == "workspace" and args.workspace_command == "list":
        manager = WorkspaceManager.for_root(args.root)
        print_json({"ok": True, "content": [record.to_dict() for record in manager.list()]})
        return
    if args.command == "workspace" and args.workspace_command == "inspect":
        manager = WorkspaceManager.for_root(args.root)
        print_json({"ok": True, "content": manager.inspect(args.workspace_id)})
        return
    if args.command == "workspace" and args.workspace_command == "cleanup":
        manager = WorkspaceManager.for_root(args.root)
        print_json(
            {
                "ok": True,
                "content": manager.cleanup(args.workspace_id, dry_run=args.dry_run),
            }
        )
        return

    if args.command == "tool" and args.tool_command == "list":
        print_json(build_runtime().run("tool.list").content)
        return

    if args.command == "model":
        loader = ProductConfigLoader(args.root)
        if args.model_command == "list":
            print_json(
                {
                    "ok": True,
                    "content": [profile.to_dict() for profile in loader.list_model_profiles()],
                }
            )
            return
        if args.model_command == "check":
            response = check_model_profile(args.root, args.profile, live=args.live)
            print_json(response)
            return

    if args.command == "run":
        builder = RunReportBuilder(args.root)
        exporter = RunReportExporter()
        if args.run_command == "list":
            print_json(
                {
                    "ok": True,
                    "content": {"runs": builder.list_runs(status=args.status)},
                    "metadata": {},
                }
            )
            return
        if args.run_command == "status":
            print_json({"ok": True, "content": builder.status(args.run_id), "metadata": {}})
            return
        if args.run_command == "report":
            report = builder.build(args.run_id)
            if args.format == "json":
                _print_text(exporter.to_json(report))
            elif args.format == "markdown":
                _print_text(exporter.to_markdown(report))
            else:
                _print_text(exporter.to_text(report))
            return
        if args.run_command == "export":
            report = builder.build(args.run_id)
            output = exporter.export(report, args.output, format_name=args.format)
            print_json(
                {
                    "ok": True,
                    "content": {"run_id": args.run_id, "output": str(output)},
                    "metadata": {},
                }
            )
            return
        if args.run_command == "abandon":
            print_json(_recovery_response(lambda: RecoveryManager(args.root).abandon(args.run_id)))
            return
        if args.run_command == "resume":
            print_json(_recovery_response(lambda: RecoveryManager(args.root).resume(args.run_id)))
            return

    if args.command == "state":
        if args.state_command == "doctor":
            report = StateDoctor(args.root).check()
            if args.json:
                print_json({"ok": report["status"] != "FAIL", "content": report, "metadata": {}})
            else:
                _print_text(_format_state_doctor(report))
            return
        if args.state_command == "repair":
            result = StateRepair(args.root).run(dry_run=args.dry_run)
            print_json({"ok": True, "content": result, "metadata": {}})
            return
        if args.state_command == "export":
            result = StateExporter(args.root).export(args.output)
            print_json({"ok": True, "content": result, "metadata": {}})
            return
        if args.state_command == "usage":
            print_json({"ok": True, "content": StateUsage(args.root).report(), "metadata": {}})
            return
        if args.state_command == "cleanup":
            result = CleanupExecutor(args.root).run(
                category="state",
                older_than_value=args.older_than,
                dry_run=args.dry_run,
                include_interrupted=args.include_interrupted,
            )
            print_json({"ok": True, "content": result, "metadata": {}})
            return

    if args.command == "lock":
        store = LockStore(args.root)
        if args.lock_command == "status":
            locks = store.list()
            content = {"locks": locks, "count": len(locks)}
            if args.json:
                print_json({"ok": True, "content": content, "metadata": {}})
            else:
                _print_text(_format_lock_status(content))
            return
        if args.lock_command == "release" and args.stale:
            released = store.release_stale()
            print_json(
                {
                    "ok": True,
                    "content": {"released": released, "count": len(released)},
                    "metadata": {},
                }
            )
            return

    if args.command == "config":
        loader = ProductConfigLoader(args.root)
        if args.config_command == "show":
            print_json({"ok": True, "content": loader.show(), "metadata": {}})
            return
        if args.config_command == "validate":
            try:
                content = loader.validate()
            except (PlatformError, LLMError) as exc:
                print_json(
                    {
                        "ok": False,
                        "content": None,
                        "metadata": {
                            "error_code": getattr(exc, "error_code", "config.invalid"),
                            "error": str(exc),
                        },
                    }
                )
                return
            print_json({"ok": True, "content": content, "metadata": {}})
            return

    if args.command == "mcp":
        root = Path(args.root)
        loader = ProductConfigLoader(root)
        try:
            platform_config = loader.load_platform_config()
            manager = MCPManager(root, platform_config, persistent=False)
            if args.mcp_command == "list":
                print_json(
                    {
                        "ok": True,
                        "content": {"servers": manager.list_servers()},
                        "metadata": {},
                    }
                )
                return
            if args.mcp_command == "status":
                print_json({"ok": True, "content": manager.status(), "metadata": {}})
                return
            if args.mcp_command == "tools":
                manager.start()
                tools = [tool.to_dict() for tool in manager.tool_definitions(args.server)]
                manager.stop()
                print_json({"ok": True, "content": {"tools": tools}, "metadata": {}})
                return
            if args.mcp_command == "check":
                content = manager.check(args.server)
                manager.stop()
                print_json({"ok": content["ok"], "content": content, "metadata": {}})
                return
            if args.mcp_command in {"enable", "disable"}:
                update_workspace_mcp_server_enabled(
                    loader.workspace_config_path,
                    args.server,
                    enabled=args.mcp_command == "enable",
                )
                print_json(
                    {
                        "ok": True,
                        "content": {
                            "server": args.server,
                            "enabled": args.mcp_command == "enable",
                        },
                        "metadata": {},
                    }
                )
                return
        except PlatformError as exc:
            print_json(
                {
                    "ok": False,
                    "content": None,
                    "metadata": {"error_code": exc.error_code, "error": str(exc)},
                }
            )
            return

    if args.command == "patch":
        root = Path(args.root)
        stream = project_event_stream(root)
        runtime = build_runtime(stream)
        if args.patch_command == "create":
            result = runtime.run(
                "patch.create",
                {"path": args.path, "content_file": args.content_file},
                workspace=root,
                cwd=root,
            )
            print_json(command_payload(result))
            return
        if args.patch_command == "preview":
            result = runtime.run(
                "patch.preview",
                {"patch_id": args.patch_id},
                workspace=root,
                cwd=root,
            )
            print_json(command_payload(result))
            return
        if args.patch_command == "apply":
            result = runtime.run(
                "patch.apply",
                {"patch_id": args.patch_id},
                workspace=root,
                cwd=root,
            )
            print_json(command_payload(result))
            return
        if args.patch_command == "rollback":
            result = runtime.run(
                "patch.rollback",
                {"patch_id": args.patch_id},
                workspace=root,
                cwd=root,
            )
            print_json(command_payload(result))
            return
        if args.patch_command == "review":
            print_json(_approval_response(lambda: review_patch(root, args.patch_id)))
            return

    if args.command == "approval":
        root = Path(args.root)
        if args.approval_command == "list":
            print_json({"ok": True, "content": list_approvals(root, include_all=args.all)})
            return
        if args.approval_command == "show":
            print_json(
                _approval_response(
                    lambda: {
                        "ok": True,
                        "content": show_approval(root, args.approval_id),
                        "metadata": {},
                    }
                )
            )
            return
        if args.approval_command == "approve":
            print_json(
                _approval_response(
                    lambda: approve_request(
                        root,
                        args.approval_id,
                        reason=args.reason,
                        apply=args.apply,
                    )
                )
            )
            return
        if args.approval_command == "deny":
            print_json(
                _approval_response(
                    lambda: deny_request(root, args.approval_id, reason=args.reason)
                )
            )
            return

    if args.command == "agent":
        if args.agent_command == "plan":
            root = Path(args.root)
            task = AgentTask.create(args.task, workspace=root)
            registry = default_skill_registry()
            selected_skills = registry.match(task.text)
            available_commands = [command.name for command in build_command_registry(root).list()]
            resolved = resolve_llm(
                root,
                profile_name=args.model,
                fake_responses=args.fake_response,
            )
            response = LLMPlanner(resolved.client, model=resolved.profile.model).create_plan(
                PlanRequest.create(
                    task=task,
                    available_commands=available_commands,
                    selected_skills=selected_skills,
                )
            )
            print_json(
                {
                    "ok": response.status == "ok",
                    "content": {
                        "plan": response.plan.to_dict() if response.plan else None,
                        "selected_skills": [skill.to_dict() for skill in selected_skills],
                        "status": response.status,
                        "error_code": response.error_code,
                    },
                }
            )
            return
        if args.agent_command == "run":
            root = Path(args.root)
            stream = project_event_stream(root, ensure_layout=True)
            runtime = build_agent_runtime(
                root=root,
                event_stream=stream,
                llm=args.llm,
                model_profile=args.model,
                fake_responses=args.fake_response,
                max_steps=args.max_steps,
            )
            if args.plan:
                result = runtime.run_planned(args.task, workspace=root, cwd=root)
            else:
                result = runtime.run(args.task, workspace=root, cwd=root)
            if args.format == "json":
                print_json(result.to_dict())
            else:
                _print_text(_format_agent_run_result(result, format_name=args.format))
            return
        if args.agent_command == "status":
            checkpoint = CheckpointStore(Path(args.root)).load_latest(args.run_id)
            if checkpoint is None:
                print_json(
                    {
                        "ok": False,
                        "error": "checkpoint not found",
                        "metadata": {"error_code": "agent.checkpoint_not_found"},
                    }
                )
                return
            print_json({"ok": True, "content": checkpoint.to_dict()})
            return
        if args.agent_command == "skills":
            registry = default_skill_registry()
            if args.skill_command == "show":
                skill = registry.get(args.skill_name)
                print_json(
                    {
                        "ok": skill is not None,
                        "content": skill.to_dict() if skill else None,
                        "metadata": (
                            {}
                            if skill is not None
                            else {"error_code": "skill.not_found"}
                        ),
                    }
                )
                return
            print_json(
                {
                    "ok": True,
                    "content": [skill.to_dict() for skill in registry.list()],
                }
            )
            return

    if args.command == "/fix":
        root = Path(args.root)
        stream = project_event_stream(root, ensure_layout=True)
        runtime = build_agent_runtime(
            root=root,
            event_stream=stream,
            max_steps=args.max_steps,
        )
        print_json(runtime.run(args.task, workspace=root, cwd=root).to_dict())
        return

    if args.command == "/status":
        checkpoint = CheckpointStore(Path(args.root)).load_latest(args.run_id)
        print_json(
            {
                "ok": checkpoint is not None,
                "content": checkpoint.to_dict() if checkpoint else None,
            }
        )
        return

    if args.command == "/test":
        root = Path(args.root)
        stream = project_event_stream(root, ensure_layout=True)
        runtime = build_agent_runtime(
            root=root,
            event_stream=stream,
            max_steps=args.max_steps,
        )
        result = runtime.run(
            "Run compileall, pytest, and ruff validation for the workspace.",
            workspace=root,
            cwd=root,
        )
        print_json(result.to_dict())
        return

    if args.command == "eval":
        root = Path(args.root)
        Workspace.init(root)
        eval_dir = Workspace.load(root).layout.state_dir / "evals"
        eval_dir.mkdir(parents=True, exist_ok=True)
        if args.eval_command == "run":
            suite = _load_eval_suite(Path(args.suite_path))
            results = EvalRunner(
                root=root,
                model_profile=args.model,
                fake_responses=args.fake_response,
            ).run_suite(suite)
            eval_run_id = new_id("evalrun")
            report_path = eval_dir / f"{eval_run_id}.json"
            report_path.write_text(
                EvalReporter().to_json(results),
                encoding="utf-8",
            )
            print_json(
                {
                    "ok": all(result.status == "passed" for result in results),
                    "content": {
                        "eval_run_id": eval_run_id,
                        "results": [result.to_dict() for result in results],
                        "report_path": str(report_path),
                    },
                }
            )
            return
        if args.eval_command == "report":
            report_path = eval_dir / f"{args.eval_run_id}.json"
            if not report_path.exists():
                print_json({"ok": False, "metadata": {"error_code": "eval.report_not_found"}})
                return
            print_json({"ok": True, "content": json.loads(report_path.read_text(encoding="utf-8"))})
            return

    if args.command == "trace":
        explorer = TraceExplorer(args.root)
        if args.trace_command == "list":
            print_json({"ok": True, "content": explorer.list_traces()})
            return
        if args.trace_command == "show":
            print_json({"ok": True, "content": explorer.show(args.trace_id)})
            return
        if args.trace_command == "timeline":
            print_json({"ok": True, "content": TimelineBuilder(explorer).build(args.trace_id)})
            return
        if args.trace_command == "cleanup":
            print_json(
                {
                    "ok": True,
                    "content": CleanupExecutor(args.root).run(
                        category="trace",
                        older_than_value=args.older_than,
                        dry_run=args.dry_run,
                    ),
                    "metadata": {},
                }
            )
            return

    if args.command == "checkpoint" and args.checkpoint_command == "inspect":
        print_json(
            {
                "ok": True,
                "content": CheckpointInspector(args.root).inspect_latest(args.run_id),
            }
        )
        return
    if args.command == "checkpoint" and args.checkpoint_command == "cleanup":
        print_json(
            {
                "ok": True,
                "content": CleanupExecutor(args.root).run(
                    category="checkpoint",
                    older_than_value=args.older_than,
                    dry_run=args.dry_run,
                    include_interrupted=args.include_interrupted,
                ),
                "metadata": {},
            }
        )
        return

    parser.print_help()


def _load_eval_suite(path: Path) -> EvalSuite:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    cases = [
        EvalCase(
            case_id=str(item.get("case_id") or new_id("evalcase")),
            name=str(item["name"]),
            task=str(item["task"]),
            workspace_fixture=item.get("workspace_fixture"),
            expected=dict(item.get("expected", {})),
            assertions=list(item.get("assertions", [])),
            metadata=dict(item.get("metadata", {})),
        )
        for item in data.get("cases", [])
    ]
    return EvalSuite(
        suite_id=str(data.get("suite_id") or new_id("evalsuite")),
        name=str(data.get("name", path.stem)),
        cases=cases,
        metadata=dict(data.get("metadata", {})),
    )


def check_model_profile(root: str | Path, profile_name: str, *, live: bool = False) -> dict:
    try:
        profile = ProductConfigLoader(root).require_model_profile(profile_name)
    except (PlatformError, LLMError) as exc:
        return {
            "ok": False,
            "content": None,
            "metadata": {"error_code": exc.error_code, "error": str(exc)},
        }
    if profile.provider == "fake":
        return {
            "ok": True,
            "content": {"profile": profile.to_dict(), "api_key_present": False, "live": False},
            "metadata": {},
        }
    resolver = SecretResolver()
    api_key_present = resolver.resolve_api_key(profile) is not None
    if not api_key_present:
        return {
            "ok": False,
            "content": {"profile": profile.to_dict(), "api_key_present": False, "live": False},
            "metadata": {"error_code": "llm.api_key_missing"},
        }
    if not live:
        return {
            "ok": True,
            "content": {"profile": profile.to_dict(), "api_key_present": True, "live": False},
            "metadata": {},
        }
    try:
        response = OpenAICompatibleLLMClient(profile=profile, secret_resolver=resolver).complete(
            LLMRequest.create(
                [LLMMessage(role="user", content="Return a short JSON finish action.")],
                model=profile.model,
            )
        )
    except LLMError as exc:
        return {
            "ok": False,
            "content": {"profile": profile.to_dict(), "api_key_present": True, "live": True},
            "metadata": {"error_code": exc.error_code, "error": str(exc)},
        }
    return {
        "ok": True,
        "content": {
            "profile": profile.to_dict(),
            "api_key_present": True,
            "live": True,
            "model": response.model,
            "usage": response.usage,
        },
        "metadata": {},
    }


def _approval_response(callback) -> dict:
    try:
        return callback()
    except ApprovalError as exc:
        return {
            "ok": False,
            "content": None,
            "metadata": {"error_code": exc.error_code, "error": str(exc)},
        }


def _recovery_response(callback) -> dict:
    try:
        return callback()
    except (RecoveryError, FileNotFoundError) as exc:
        return {
            "ok": False,
            "content": None,
            "metadata": {
                "error_code": getattr(exc, "error_code", "recovery.not_found"),
                "error": str(exc),
            },
        }


def _print_text(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", errors="backslashreplace").decode("ascii"))


def _format_agent_run_result(result, *, format_name: str) -> str:
    markdown = format_name == "markdown"
    heading = "# Agent Run Report" if markdown else "Agent Run Report"
    lines = [
        heading,
        "",
        _kv_line("运行结果", _status_label(result.status), markdown=markdown),
        _kv_line("执行步骤", str(len(result.steps)), markdown=markdown),
    ]
    if result.metadata.get("finalized_after_max_steps"):
        lines.append(_kv_line("收尾方式", "达到步数上限后生成最终总结", markdown=markdown))

    final_message = _clean_display_text(result.final_message).strip()
    if final_message:
        lines.extend(["", "## 最终总结" if markdown else "最终总结", "", final_message])

    if result.steps:
        lines.extend(["", "## 执行过程" if markdown else "执行过程", ""])
        if markdown:
            lines.extend(
                [
                    "| 步骤 | 操作 | 结果 | 说明 |",
                    "|---:|---|---|---|",
                    *[_format_agent_step_table_row(step) for step in result.steps],
                ]
            )
        else:
            lines.extend(_format_agent_step_text(step) for step in result.steps)

    return "\n".join(lines).rstrip() + "\n"


def _format_agent_step_table_row(step) -> str:
    operation, status, note = _agent_step_display(step)
    return f"| {step.index} | {operation} | {status} | {_markdown_cell(note)} |"


def _format_agent_step_text(step) -> str:
    operation, status, note = _agent_step_display(step)
    return f"{step.index}. {operation}: {status}。{note}"


def _agent_step_display(step) -> tuple[str, str, str]:
    action = step.action
    observation = step.observation
    if action is None:
        title = "解析模型输出"
    elif action.type == "call_tool":
        title = _command_display_name(action.command_name or "call_tool")
    elif action.type == "finish":
        title = "生成最终总结"
    else:
        title = action.type
    if observation is None:
        return title, _status_label(step.state_after.value), "已完成。"
    return title, _status_label(observation.status), _agent_observation_note(step)


def _agent_observation_note(step) -> str:
    observation = step.observation
    if observation is None:
        return "已完成。"
    result = observation.tool_result
    command_name = step.action.command_name if step.action is not None else None
    if result is not None:
        content = result.content
        if command_name == "workspace.info" and isinstance(content, dict):
            return f"工作区：{_clean_display_text(str(content.get('root', '')))}"
        if command_name == "git.diff":
            stderr = str(content.get("stderr", "")) if isinstance(content, dict) else ""
            if "Not a git repository" in stderr:
                return "当前目录不是 Git 仓库，已跳过变更检查。"
            if result.ok:
                return "Git 变更检查完成。"
            return _command_failure_note(content)
        if command_name == "run.compileall":
            return "Python 语法检查通过。" if result.ok else _command_failure_note(content)
        if command_name == "run.pytest":
            return _pytest_note(content, ok=result.ok)
        if command_name == "run.ruff":
            return "代码风格检查通过。" if result.ok else _command_failure_note(content)
        if command_name == "tool.list":
            if isinstance(content, list):
                return f"列出 {len(content)} 个 agent 可用命令。"
            return "可用命令已列出。"
    if observation.error_code:
        summary = _shorten(_clean_display_text(observation.summary), max_chars=100)
        return f"{summary}（{observation.error_code}）"
    return _shorten(_clean_display_text(observation.summary), max_chars=100)


def _kv_line(key: str, value: str, *, markdown: bool) -> str:
    return f"- **{key}:** `{value}`" if markdown else f"{key}: {value}"


def _command_display_name(command_name: str) -> str:
    labels = {
        "workspace.info": "读取工作区信息",
        "git.diff": "检查 Git 变更",
        "run.compileall": "Python 语法检查",
        "run.pytest": "运行测试",
        "run.ruff": "代码风格检查",
        "tool.list": "查看可用命令",
        "patch.create": "创建补丁",
        "patch.preview": "预览补丁",
        "patch.apply": "应用补丁",
        "patch.rollback": "回滚补丁",
    }
    return labels.get(command_name, command_name)


def _status_label(status: str) -> str:
    labels = {
        "ok": "成功",
        "error": "失败",
        "cancelled": "已取消",
        "completed": "完成",
        "checkpointing": "已记录",
    }
    return labels.get(status, status)


def _pytest_note(content: Any, *, ok: bool) -> str:
    if isinstance(content, dict):
        stdout = str(content.get("stdout", ""))
        if ok:
            passed = _passed_count(stdout)
            if passed:
                return f"{passed} 个测试通过。"
            command = " ".join(str(part) for part in content.get("command", []))
            if "--co" in command:
                return "测试收集完成。"
            return "测试通过。"
        return _command_failure_note(content)
    return "测试通过。" if ok else "测试失败。"


def _command_failure_note(content: Any) -> str:
    if not isinstance(content, dict):
        return "命令执行失败。"
    exit_code = content.get("exit_code")
    stderr = _first_non_empty_line(str(content.get("stderr", "")))
    stdout = _first_non_empty_line(str(content.get("stdout", "")))
    detail = stderr or stdout or str(content.get("error", "命令执行失败。"))
    if exit_code is None:
        return _shorten(_clean_display_text(detail), max_chars=100)
    return _shorten(_clean_display_text(f"退出码 {exit_code}：{detail}"), max_chars=100)


def _passed_count(text: str) -> str:
    tokens = text.replace(",", " ").split()
    for index, token in enumerate(tokens[:-1]):
        if token.isdigit() and tokens[index + 1] == "passed":
            return token
    return ""


def _first_non_empty_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _markdown_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")


def _shorten(text: str, *, max_chars: int) -> str:
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 14].rstrip() + " ...[trimmed]"


def _clean_display_text(text: str) -> str:
    decoded = _decode_unicode_escape_sequences(text)
    while "\\\\" in decoded:
        decoded = decoded.replace("\\\\", "\\")
    return decoded


def _decode_unicode_escape_sequences(text: str) -> str:
    if "\\u" not in text:
        return text

    def replace_at(index: int) -> tuple[str, int]:
        code = text[index + 2 : index + 6]
        if len(code) == 4 and all(char in "0123456789abcdefABCDEF" for char in code):
            prefix = "\\" if index > 0 and text[index - 1] in {":", "\\"} else ""
            return prefix + chr(int(code, 16)), index + 6
        return text[index], index + 1

    decoded: list[str] = []
    index = 0
    while index < len(text):
        if text.startswith("\\u", index):
            char, index = replace_at(index)
            decoded.append(char)
        elif text.startswith("\\\\u", index):
            char, next_index = replace_at(index + 1)
            decoded.append(char)
            index = next_index
        else:
            decoded.append(text[index])
            index += 1
    return "".join(decoded)


def _format_state_doctor(report: dict) -> str:
    lines = [
        f"State doctor: {report['status']}",
        f"State dir: {report['state_dir']}",
        f"Problems: {report['problem_count']}",
    ]
    for problem in report["problems"]:
        lines.append(
            " - "
            f"{problem['severity']} {problem['problem_type']} "
            f"{problem['path']} {problem.get('line') or ''}".rstrip()
        )
        lines.append(f"   action: {problem['recommended_action']}")
    return "\n".join(lines)


def _format_lock_status(content: dict) -> str:
    lines = [f"Locks: {content['count']}"]
    for lock in content["locks"]:
        lines.append(
            f" - {lock['lock_type']} {lock['lock_id']} stale={lock.get('stale', False)}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    main()

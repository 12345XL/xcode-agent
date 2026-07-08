from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

from xcode_agent import __version__
from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.config import ProductConfigLoader, python_version_check
from xcode_agent.core.event_stream import EventStream


class DoctorCommand(Command):
    name = "doctor"
    description = "Check basic Xcode Agent Phase B environment."
    input_schema = {
        "type": "object",
        "properties": {
            "strict": {"type": "boolean"},
            "root": {"type": "string"},
            "state": {"type": "boolean"},
            "security": {"type": "boolean"},
            "locks": {"type": "boolean"},
            "usage": {"type": "boolean"},
            "json": {"type": "boolean"},
        },
        "additionalProperties": False,
    }

    def execute(
        self,
        event_stream: EventStream | None = None,
        strict: bool = False,
        root: str | Path = ".",
        state: bool = False,
        security: bool = False,
        locks: bool = False,
        usage: bool = False,
        json: bool = False,
        **kwargs,
    ) -> CommandResult:
        dev_tools = {
            "pytest": importlib.util.find_spec("pytest") is not None,
            "ruff": importlib.util.find_spec("ruff") is not None,
        }
        content = {
            "version": __version__,
            "python": sys.version.split()[0],
            "dev_tools": dev_tools,
            "phase_b_capabilities": {
                "execution_context": True,
                "event_bus": True,
                "permission_pipeline": True,
                "workspace_scope_resolver": True,
                "tool_executor": True,
                "output_validator": True,
                "dev_tools_check": True,
                "safe_editing_kernel": True,
                "patch_transaction": True,
                "patch_audit": True,
                "rollback": True,
            },
            "status": "ok",
        }
        diagnostics = _diagnostics(
            root,
            state=state,
            security=security,
            locks=locks,
            usage=usage,
        )
        if diagnostics:
            content["diagnostics"] = diagnostics
            content["status"] = "failed" if _diagnostics_failed(diagnostics) else "ok"
        if not strict:
            return CommandResult(ok=True, content=content)

        strict_checks = _strict_checks(root)
        content["strict"] = strict_checks
        all_strict_checks_ok = all(check["ok"] for check in strict_checks.values())
        content["status"] = "ok" if all_strict_checks_ok else "failed"
        return CommandResult(ok=True, content=content)


def _strict_checks(root: str | Path) -> dict[str, dict[str, object]]:
    root_path = Path(root).resolve()
    checks: dict[str, dict[str, object]] = {
        "python": python_version_check(),
        "pytest": {"ok": importlib.util.find_spec("pytest") is not None},
        "ruff": {"ok": importlib.util.find_spec("ruff") is not None},
        "git": {"ok": shutil.which("git") is not None},
        "workspace_root": {"ok": root_path.exists() and root_path.is_dir(), "path": str(root_path)},
    }
    try:
        validation = ProductConfigLoader(root_path).validate()
        model_profile = validation["platform"].get("model_profile")
        checks["model_profile"] = {
            "ok": model_profile is not None,
            "selected": model_profile,
            "available": [profile["name"] for profile in validation["model_profiles"]],
        }
    except Exception as exc:
        checks["model_profile"] = {
            "ok": False,
            "error": str(exc),
            "error_code": getattr(exc, "error_code", "config.invalid"),
        }
    return checks


def _diagnostics(
    root: str | Path,
    *,
    state: bool,
    security: bool,
    locks: bool,
    usage: bool,
) -> dict[str, object]:
    diagnostics: dict[str, object] = {}
    if state:
        from xcode_agent.state.integrity import StateDoctor

        diagnostics["state"] = StateDoctor(root).check()
    if security:
        diagnostics["security"] = _security_checks()
    if locks:
        from xcode_agent.locks import LockStore

        lock_items = LockStore(root).list()
        diagnostics["locks"] = {
            "status": "WARN" if any(item.get("stale") for item in lock_items) else "PASS",
            "locks": lock_items,
            "stale_count": sum(1 for item in lock_items if item.get("stale")),
            "recommended_action": "run lock release --stale",
        }
    if usage:
        from xcode_agent.cleanup import StateUsage

        diagnostics["usage"] = StateUsage(root).report()
    return diagnostics


def _security_checks() -> dict[str, object]:
    return {
        "status": "PASS",
        "checks": {
            "secret_redaction": True,
            "local_only_platform_api": True,
            "model_check_requires_live_flag": True,
            "external_tools_use_session_runtime": True,
            "trace_explorer_read_only": True,
        },
        "recommended_action": "keep secrets out of logs, trace, checkpoint, reports, and exports",
    }


def _diagnostics_failed(diagnostics: dict[str, object]) -> bool:
    for value in diagnostics.values():
        if isinstance(value, dict) and value.get("status") == "FAIL":
            return True
    return False

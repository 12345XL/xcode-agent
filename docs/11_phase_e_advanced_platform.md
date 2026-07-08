# 11 Phase E Advanced Platform

Phase E adds a local platform layer on top of the completed Phase A/B/C/D
runtime. It does not expand agent authority; it adds configuration,
observability, local integration, evaluation, sandbox abstraction, and approval
controls while preserving the existing safety chain.

## Architecture

```text
User / CLI / Local API / EvalRunner
  -> Platform Layer
  -> AgentRuntime / PlanExecutor
  -> SessionRuntime
  -> PermissionPipeline
  -> ToolExecutor
  -> controlled Command / optional SandboxRunner below command execution
  -> ToolResult
  -> EventBus / Trace / Checkpoint
```

## Delivered Modules

- `platform`: platform config, policy profiles, sandbox profiles, validation,
  and local-only defaults.
- `workspace.manager`: workspace registration, listing, inspection, health
  check, and dry-run cleanup limited to `.xcode` state.
- `sandbox`: `SandboxRunner` protocol, `SandboxRunRequest`,
  `SandboxRunResult`, `LocalSandboxRunner`, and read-only policy checks.
- `approval`: approval request, decision, policy result, approval policy, and
  state-dir store.
- `platform_api`: local-only API service object, local server skeleton, and
  route handlers for runs, run events, plans, skills, workspaces, patch
  approval, and rollback.
- `external_tools`: external tool manifest, policy, command wrapper, echo
  adapter, and MCP adapter skeleton.
- `evals`: eval case, suite, runner, assertions, and JSON/Markdown reporter.
- `observability`: trace explorer, timeline builder, and checkpoint inspector.

## Safety

- Platform API defaults to `127.0.0.1` and rejects remote access.
- Platform API v1 remains local-only; the server skeleton only binds local
  hosts by default.
- External tools are disabled or approval-gated by default.
- MCP returns `external_tool.mcp_not_configured` until explicitly configured.
- `patch.apply` requires approval by default.
- Platform patch approval writes an `ApprovalDecision` before any requested
  `patch.apply`, and the apply still goes through `SessionRuntime`.
- Destructive operations are denied by default.
- Tool execution still goes through `SessionRuntime`.
- Permissions still go through `PermissionPipeline`.
- File edits still go through Phase B patch commands.
- `AgentRuntime` and `PlanExecutor` do not directly call `SandboxRunner`.
- EvalRunner uses temporary or fixture workspaces and does not directly modify
  source files.
- Trace Explorer and Checkpoint Inspector are read-only.

## CLI

```bash
xcode-agent workspace register <path>
xcode-agent workspace list
xcode-agent workspace inspect <workspace_id>
xcode-agent workspace cleanup <workspace_id> --dry-run
xcode-agent eval run tests/evals/phase_e_smoke.json
xcode-agent eval report <eval_run_id>
xcode-agent trace list
xcode-agent trace show <trace_id>
xcode-agent trace timeline <trace_id>
xcode-agent checkpoint inspect <run_id>
```

## Out Of Scope

Phase E v1 does not implement multi-agent orchestration, sub-agents, public
remote API, complete web/TUI/desktop UI, complete Docker orchestration, plugin
marketplace, automatic internet search, or arbitrary shell execution.

Phase F is implemented separately as the Open Source MVP Productization layer.
Phase G has not been started.

## Validation

```bash
py -3.13 -m compileall -q src tests
py -3.13 -m pytest -q
py -3.13 -m ruff check .
```

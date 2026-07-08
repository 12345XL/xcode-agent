# XCODE.md

## Phase F Addendum

Phase F is now the active completed phase for this project: Open Source MVP
Productization. Phase A, Phase B.0, Phase B, Phase C, Phase D, and Phase E
remain complete and must not be reinterpreted, removed, or bypassed.

Phase F rules:

1. The project remains local-first and must not become a commercial SaaS,
   public remote API, full UI product, plugin marketplace, or multi-agent
   system in Phase F.
2. Real model support must stay behind model profiles and the LLM transport
   abstraction.
3. The `fake` model profile must remain available for offline tests, demos,
   and CI.
4. API keys and provider secrets must be read from environment variables, not
   repository files.
5. CLI, trace, checkpoint, report, and audit output must not expose API keys or
   provider secrets.
6. File edits must continue through `patch.create`, `patch.preview`, and
   approval-gated `patch.apply`.
7. `approval approve --apply` must delegate patch application to
   `SessionRuntime`.
8. `model check` must stay offline unless a live check is explicitly requested.
9. `xcode-agent init --force` must not silently destroy user content; user
   guidance must be preserved or backed up.
10. Release readiness must be verifiable by compileall, pytest, ruff, CLI
   smoke, examples smoke, docs checks, and secret leak checks.
11. Phase G has not started.
12. Any change to phase definitions, roadmap, deliverables, or milestone
   meaning requires explicit user confirmation before execution.

Recommended Phase F validation:

```bash
py -3.13 -m compileall -q src tests
py -3.13 -m pytest -q
py -3.13 -m ruff check .
```

## Phase E Addendum

Phase E is a completed phase for this project: Advanced Platform.
Phase A, Phase B.0, Phase B, Phase C, and Phase D remain complete and must not
be reinterpreted, removed, or bypassed.

Phase E rules:

1. PlatformConfig and profiles must default to local-only, offline, and
   approval-aware behavior.
2. WorkspaceManager may register, list, inspect, and dry-run cleanup workspace
   state, but cleanup must be limited to `.xcode` state.
3. SandboxRunner is an execution-layer abstraction. AgentRuntime and
   PlanExecutor must not call it directly.
4. ApprovalPolicy must protect risky operations. `patch.apply` and external
   tools are approval-gated by default.
5. Platform API v1 is local-only by default and must not expose public remote
   access.
6. Platform API must not directly write workspace files or bypass
   AgentRuntime, PlanExecutor, SessionRuntime, PermissionPipeline, or patch
   commands.
7. External tools must register as commands and execute through SessionRuntime
   and PermissionPipeline.
8. MCP support is a skeleton only; unconfigured MCP returns
   `external_tool.mcp_not_configured`.
9. EvalRunner must not directly modify source files.
10. Trace Explorer and Checkpoint Inspector are read-only.
11. Phase E does not include multi-agent orchestration, sub-agents, public API,
   complete web/TUI/desktop UI, complete Docker orchestration, plugin
   marketplace, or automatic internet search.
12. Any change to phase definitions, roadmap, deliverables, or milestone
   meaning requires explicit user confirmation before execution.

Recommended Phase E validation:

```bash
py -3.13 -m compileall -q src tests
py -3.13 -m pytest -q
py -3.13 -m ruff check .
```

## Phase D Addendum

Phase D is a completed phase for this project: Planning, Skills
and Context Intelligence. Phase A, Phase B.0, Phase B, and Phase C remain
complete and must not be reinterpreted, removed, or bypassed.

Phase D rules:

1. Planner may produce a `TaskPlan`, but it must not execute tools.
2. Plan parsing must reject direct-write intent, unknown commands, and
   shell-like tools.
3. Plan execution must advance `PlanStep` state in order and stop on the first
   failed step.
4. Skills may recommend tools, context rules, validation rules, and safety
   rules, but they must not execute tools.
5. Skill loading must validate definitions without executing tools.
6. ContextAssembler v2 may retrieve, rank, and compress context, but it must
   not write project files.
7. ContextMemory is lightweight recent memory only; it must not become a
   separate execution path.
8. AgentRuntime may accept a plan and selected skills, but controlled tool
   actions still execute through SessionRuntime.
9. PermissionPipeline remains the command-level permission boundary.
10. File edits must go through `patch.create`, `patch.preview`, `patch.apply`,
   or `patch.rollback`.
11. Checkpoints must record Phase D metadata when available: `plan_id`,
   `current_plan_step_id`, `selected_skill_ids`, `context_bundle_id`, and
   context budget report.
12. Phase D emits planning, skill, and context v2 events for requested,
   parsed/generated, matched/loaded/rejected, compressed, completed, and failed
   paths where applicable.
13. Phase D does not include multi-agent orchestration, sub-agents, complex
   TaskGraph/DAG scheduling, deep MCP integration, sandbox platform work, TUI,
   or web/desktop UI.
14. Any change to phase definitions, roadmap, deliverables, or milestone meaning
   requires explicit user confirmation before execution.

Recommended Phase D validation:

```bash
py -3.13 -m compileall -q src tests
py -3.13 -m pytest -q
py -3.13 -m ruff check .
```

## Project Principles

1. Read files before proposing or applying modifications.
2. Any write operation must produce auditable events or records.
3. Paths that fail Workspace PathGuard must not be read or written.
4. Phase B forbids direct source-file writes; edits must use PatchTransaction.
5. SessionRuntime is the command-level execution entry point.
6. ToolRuntime remains the tool-level execution entry point.
7. PermissionPipeline is the command-level permission boundary.
8. PermissionPolicy remains the tool-level permission boundary.
9. `CommandRegistry.execute()` is only a legacy compatibility path; new command
   execution must go through SessionRuntime.
10. New behavior must include focused tests.

## Prohibitions

- Do not bypass ToolRuntime or SessionRuntime to access or mutate the workspace.
- Do not bypass SessionRuntime in new CLI execution paths.
- Do not apply edits from partial or metadata-only snapshots.
- Do not write files when hash or mtime conflicts are detected.
- Do not put secrets, `.env` content, or local absolute machine paths into docs
  or test snapshots.
- Do not let UI layers directly control tool execution details.
- Do not move Phase F work into Phase G or redefine phase boundaries without
  explicit user confirmation.

这是 Xcode Agent 的项目级规则文件。Agent Runtime 和 Context Intelligence
在后续阶段应该优先读取本文件，并把它作为项目操作规则的一部分注入上下文。

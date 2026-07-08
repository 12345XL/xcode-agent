# 08 Roadmap

## Phase C Completion Note

Phase C is implemented as the Single Agent Runtime layer on top of Phase A,
Phase B.0, and Phase B. It adds:

- Agent data models and explicit state machine.
- LLMClient abstraction, FakeLLMClient, and OpenAI-compatible adapter skeleton.
- AgentActionParser with JSON validation and command allowlist.
- MessageHistory for LLM context.
- ContextAssembler v1 with XCODE.md priority and fallback warnings.
- AgentCheckpoint and CheckpointStore.
- AgentRuntime MVP with max_steps, agent.* events, SessionRuntime tool calls,
  observations, and checkpoints.
- Controlled development commands: git.diff, run.compileall, run.pytest,
  run.ruff.
- CLI entry points for agent run/status and slash-command aliases.
- Integration coverage proving the agent uses Phase B patch flow.

## Phase D Completion Note

Phase D is implemented as the Planning, Skills and Context Intelligence layer
on top of Phase C. It adds:

- `TaskPlan`, `PlanStep`, `PlanStatus`, and `PlanStepStatus`.
- Planner abstraction, `FakePlanner`, and `PlanParser`.
- Skill model, registry, matcher, and built-in skills.
- ContextAssembler v2 with retriever, ranker, compressor, and budget reports.
- Planned AgentRuntime execution metadata and `run_planned(...)`.
- CLI commands for `agent plan`, `agent skills`, and `agent run --plan`.
- Planning, skill, and context v2 events plus checkpoint metadata.

Phase D intentionally excludes multi-agent orchestration, sub-agents, complex
TaskGraph or DAG scheduling, deep MCP integration, Docker sandboxing, TUI, and
UI work. Those exclusions remain outside Phase D, and only the scoped Phase E
v1 platform items below were accepted into Phase E. Any later roadmap expansion
requires explicit user confirmation.

## Phase A: Core Protocol Foundation

- Workspace
- Storage Layout
- EventStream
- TraceStore
- PermissionPolicy
- Tool Definition
- ToolRegistry
- ToolRuntime
- CommandRegistry
- ContextAssembler skeleton

## Phase B.0: Runtime Foundation / Command Execution Kernel

- ExecutionContext
- EventBus
- PermissionPipeline
- WorkspaceScopeResolver
- ToolExecutor
- OutputValidator
- SessionRuntime
- command-level event matrix

## Phase B: Safe Editing Kernel

- FileSnapshot
- CreatePatch
- ApplyPatch
- RollbackPatch
- DiffPreview
- mtime/hash validation
- partial read edit prohibition
- patch/audit records

## Phase C: Single Agent Runtime

- LLMClient
- OpenAI-compatible Chat Completions
- MessageHistory
- AgentRuntime async event loop
- ToolCall parsing
- XCODE.md project rule loading
- GitDiff
- RunPytest
- Checkpoint

## Phase D: Planning, Skills and Context Intelligence

- TaskPlan / PlanStep
- Planner Protocol / FakePlanner
- PlanParser
- PlanExecutor
- Skill model / SkillRegistry / SkillMatcher
- Built-in skills
- ContextAssembler v2
- ContextRetriever / ContextRanker / ContextCompressor
- ContextBudgetReport
- Phase D CLI: `agent plan`, `agent skills`, `agent run --plan`
- Planning / skill / context v2 events
- Checkpoint Phase D metadata

## Phase E: Advanced Platform

Phase E v1 is the Advanced Platform layer. It adds local-first platform
capabilities around the completed Phase A/B/C/D runtime while preserving the
existing safety chain.

Phase E v1 includes:

- Platform Config / Profiles
- Workspace Manager
- Sandbox Abstraction
- Approval Policy
- Platform API v1 local-only
- External Tool / MCP Adapter skeleton
- Evaluation Harness
- Trace Explorer CLI
- Full Platform Integration Test

Phase E v1 does not include:

- multi-agent orchestration
- sub-agent or teammate mechanisms
- public API
- full Web UI, TUI, or Desktop UI
- full Docker orchestration
- plugin marketplace
- automatic internet search
- benchmark platform as a major platform feature
- multi-provider platform expansion as a required Phase E deliverable

Platform API remains local-only by default. ApprovalPolicy protects risky
operations, and `patch.apply` still runs through `SessionRuntime`,
`PermissionPipeline`, and the Phase B patch flow after approval.

## Phase F: Open Source MVP Productization

Phase F is the Open Source MVP productization layer. It keeps the Phase A-E
runtime and platform architecture intact while making the project installable,
initializable, configurable, understandable, testable, and safer to publish.

Phase F includes:

- Real LLM profile primitives behind an OpenAI-compatible transport.
- Built-in `fake` model profile for offline tests and demos.
- Secure product config under `.xcode-agent/`.
- Environment-variable based API key loading and secret redaction.
- Packaging metadata, version CLI, and editable install support.
- First-run `xcode-agent init` templates and strict doctor checks.
- Interactive approval and patch review CLI.
- Approval-gated `approval approve --apply` through `SessionRuntime`.
- Reproducible demo projects under `examples/`.
- CI workflow, release checklist, and open source readiness docs.
- Security model documentation.
- README polish for the open source MVP.
- Full Phase F product integration acceptance coverage.

Phase F does not include:

- multi-agent orchestration
- sub-agent or teammate mechanisms
- public remote API
- full Web UI, TUI, or Desktop UI
- plugin marketplace
- commercial SaaS features
- automatic internet search

## Phase G: Commercial-lite Hardening

Phase G is the local commercial-lite hardening layer. It keeps the Phase A-F
runtime and productization architecture intact while improving long-term local
reliability, recovery, diagnostics, auditability, and retention.

Phase G includes:

- Run report and export for trace, checkpoint, patch audit, and approval state.
- State doctor for corrupted checkpoint, trace, approval, patch audit, and run
  state.
- State repair with default dry-run and backup-before-repair behavior.
- Redacted state export for local troubleshooting.
- Interrupted run status, abandon, and conservative resume.
- Workspace write lock, patch apply lock, approval decision lock, lock status,
  and stale lock release.
- State usage, trace cleanup, checkpoint cleanup, state cleanup, protected item
  handling, and cleanup reports.
- Doctor diagnostics for state, security, locks, and usage.
- Phase G reliability integration coverage.
- Operational documentation.

Phase G does not include:

- multi-agent orchestration
- sub-agent or teammate mechanisms
- commercial SaaS
- team accounts
- billing
- public remote API
- full Web UI, TUI, or Desktop UI
- plugin marketplace
- automatic internet search

Phase H remains the future candidate for Multi-agent and Sub-agent runtime
work. Any Phase H planning or roadmap expansion requires explicit user
confirmation.

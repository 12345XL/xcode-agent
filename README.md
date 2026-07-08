# xcode-agent

## Interactive Agent

Install the project in editable mode, then start Xcode Agent from any workspace:

```powershell
py -3.13 -m pip install -e .
cd D:\path\to\your\project
xcode
```

The default interface is a Textual + Rich terminal UI inspired by Claude Code,
with the `SummerLight` identity, a workspace welcome card, conversation view,
status bar, and multiline task input. The first launch asks you to trust the
current folder before the agent can read, edit, or execute files there. Trust is
remembered for later sessions. Inside the session, enter a task directly or use
`/help`, `/model`, `/key`, `/plan`, `/status`, `/clear`, and `/exit`. API keys can
be stored in the operating system credential manager from the TUI, so they are
available across workspaces without being written to project configuration.
Environment variables take priority over stored credentials. Use
`xcode --model deepseek` to override the configured workspace model for one
session, or `xcode --classic` to use the line-oriented fallback.

`xcode-agent` is a local-first code-agent MVP with safe patch flow, model
profiles, planning, context assembly, approval-gated edits, examples, CI, and a
documented security model, run reports, state recovery, locks, cleanup, and
diagnostics.

Current status: **Commercial-lite Hardening complete / Phase G**.
The Open Source MVP / Phase F remains complete and preserved.

The project name is a code name. It is not Apple Xcode.

## What It Does

- Runs a single local agent loop through controlled commands.
- Uses `SessionRuntime` and `PermissionPipeline` for command execution.
- Creates file changes through `patch.create`, `patch.preview`, and
  `patch.apply`.
- Gates patch application through approval workflows.
- Uses OpenAI-compatible real model profiles in production and keeps fake
  clients only for explicit offline tests.
- Keeps product config under `.xcode-agent/` and runtime state under `.xcode/`.
- Provides examples, CI, release checklist, and security documentation.
- Generates run reports and redacted state exports for troubleshooting.
- Detects corrupted state and supports default dry-run repair.
- Protects write-capable runs and patch apply with local locks.
- Provides default dry-run cleanup for traces, checkpoints, and reports.

## Install

Requirements:

- Python 3.12 or newer.
- `pytest` and `ruff` for development validation.
- `git` for normal repository work and strict doctor checks.

Install for development:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -e .[dev]
```

Check the installed CLI:

```bash
xcode-agent --version
xcode-agent version
```

Without installing:

```bash
PYTHONPATH=src python -m xcode_agent.cli --version
```

## Quickstart

Create first-run workspace files:

```bash
xcode-agent init .
xcode-agent doctor --strict --root .
xcode-agent config --root . validate
xcode-agent model --root . list
xcode-agent doctor --root . --state --security --locks --usage --json
```

Configure a real API key and run the agent:

```bash
export OPENAI_API_KEY=...
xcode-agent agent run "Inspect workspace and propose a safe plan." --plan --root . --model default
```

Run validation:

```bash
python -m compileall -q src tests
python -m pytest -q
python -m ruff check .
```

## Explicit Offline Test Mode

The fake profile is available only when explicitly selected for deterministic
tests. Normal runs resolve the configured real model profile.

```bash
xcode-agent model --root . check fake
xcode-agent agent run "Inspect workspace and finish." --root . --model fake
```

Unit tests and CI may explicitly select the fake profile so they remain
reproducible in fresh checkouts without changing production defaults.

## Running With A Real Model

Real model use goes through an OpenAI-compatible profile. The built-in
`default` profile reads the API key from `OPENAI_API_KEY`.

```bash
export OPENAI_API_KEY=...
xcode-agent model --root . check default
xcode-agent agent run "Fix the failing pytest test." --plan --root . --model default
```

On PowerShell:

```powershell
$env:OPENAI_API_KEY = "..."
xcode-agent model --root . check default
xcode-agent agent run "Fix the failing pytest test." --plan --root . --model default
```

Notes:

- `model check` is offline by default.
- Use `model check --live` only when you intentionally want a provider request.
- Config files should store `api_key_env`, not real API-key values.

## Configuration

Workspace product config lives under `.xcode-agent/`:

```text
.xcode-agent/
  config.toml
  models.toml
```

Useful commands:

```bash
xcode-agent config --root . show
xcode-agent config --root . validate
xcode-agent model --root . list
xcode-agent model --root . check default
```

Config precedence:

```text
CLI arguments
workspace .xcode-agent/models.toml
workspace .xcode-agent/config.toml
user models.toml
user config.toml
built-in defaults
```

Secrets are resolved dynamically by `SecretResolver` and are excluded from the
config merge.

## Approval And Patch Review

File edits should follow the patch flow:

```text
patch.create -> patch.review -> approval approve --apply -> audit / rollback
```

Create and review a patch:

```bash
xcode-agent patch --root . create README.md --content-file new-readme.txt
xcode-agent patch --root . review <patch-id>
```

Inspect and approve:

```bash
xcode-agent approval --root . list
xcode-agent approval --root . show <approval-id>
xcode-agent approval --root . approve <approval-id> --apply
```

Deny instead:

```bash
xcode-agent approval --root . deny <approval-id> --reason "not the right change"
```

`approval approve --apply` delegates to `SessionRuntime` and runs
`patch.apply`; the approval CLI is not a direct file writer.

## Run Reports And Diagnostics

Phase G adds commercial-lite local operations:

```bash
xcode-agent run list --root .
xcode-agent run status <run-id> --root .
xcode-agent run report <run-id> --root . --format json
xcode-agent run export <run-id> --root . --output report.md
xcode-agent state doctor --root . --json
xcode-agent state repair --root .
xcode-agent state export --root . --output state.zip
xcode-agent lock status --root . --json
xcode-agent state usage --root .
xcode-agent state cleanup --root . --older-than 30d
```

Repair and cleanup default to dry-run. Run reports, state export, cleanup
output, and doctor diagnostics provide secrets redaction.

## Examples

Examples live in [examples](examples/):

- [broken_pytest_project](examples/broken_pytest_project/)
- [ruff_cleanup_project](examples/ruff_cleanup_project/)
- [docs_update_project](examples/docs_update_project/)
- [patch_approval_project](examples/patch_approval_project/)

Each demo includes `README.md`, `run_demo.md`, `eval.json`, `initial_state/`,
and `expected_result/`.

Run examples smoke tests:

```bash
python -m pytest -q tests/examples
```

## Safety Model

Read [docs/security_model.md](docs/security_model.md) for the full security
model.

Short version:

- Local-first by default.
- Platform API is local-only.
- Tool execution goes through `SessionRuntime`.
- Permission checks go through `PermissionPipeline`.
- Project file changes go through Patch Flow.
- `ApprovalPolicy` gates patch application.
- External tools are disabled or approval-gated by default.
- API keys are read from environment variables and redacted from output.
- Trace Explorer is read-only.
- EvalRunner must not directly edit source files.
- Repair and cleanup default to dry-run.
- `patch.apply` and write-capable agent runs use local locks.
- Resume does not automatically apply old patches.

## Architecture Overview

Main layers:

```text
CLI / Local API
  -> AgentRuntime / PlanExecutor
  -> SessionRuntime
  -> PermissionPipeline
  -> ToolExecutor
  -> ToolResult
  -> EventBus / Trace / Checkpoint
```

Important packages:

- `src/xcode_agent/agent`: single-agent runtime.
- `src/xcode_agent/commands`: controlled command objects.
- `src/xcode_agent/core`: runtime, execution context, tool result plumbing.
- `src/xcode_agent/permissions`: permission pipeline and workspace checks.
- `src/xcode_agent/editing`: patch transaction and audit records.
- `src/xcode_agent/approval`: approval model, store, policy, workflow.
- `src/xcode_agent/llm`: fake and OpenAI-compatible model clients.
- `src/xcode_agent/config`: product config and first-run init.
- `src/xcode_agent/planning`: task plans and planned execution.
- `src/xcode_agent/skills`: built-in and loadable skills.
- `src/xcode_agent/context`: context assembly.
- `src/xcode_agent/platform_api`: local-only API service.
- `src/xcode_agent/evals`: eval runner and reporter.
- `src/xcode_agent/observability`: trace and checkpoint inspection.
- `src/xcode_agent/reports`: run report and export.
- `src/xcode_agent/state`: state doctor, repair, and export.
- `src/xcode_agent/recovery`: interrupted run recovery primitives.
- `src/xcode_agent/locks`: workspace and patch locks.
- `src/xcode_agent/cleanup`: state usage and retention cleanup.

## Roadmap

Completed:

- Phase A: Core Protocol Foundation.
- Phase B.0: Runtime Foundation.
- Phase B: Safe Editing Kernel.
- Phase C: Single Agent Runtime.
- Phase D: Planning, Skills and Context Intelligence.
- Phase E: Advanced Platform.
- Phase F.1-F.10: real LLM profiles, secure config, packaging, init,
  approval CLI, examples, CI, security docs, README polish, and full MVP
  integration acceptance.
- Phase G.1-G.8: run reports, state doctor/repair/export, recovery, locks,
  cleanup, doctor diagnostics, reliability tests, and operational docs.

Next:

- Phase H is the future candidate for Multi-agent and Sub-agent runtime.

Not in Phase G:

- Multi-agent orchestration.
- Sub-agents or teammate mechanisms.
- Public remote API.
- Full Web UI, TUI, or Desktop UI.
- Plugin marketplace.
- Commercial SaaS features.
- Automatic internet search.

## Contributing

Before sending changes:

```bash
python -m compileall -q src tests
python -m pytest -q
python -m ruff check .
```

Keep changes inside the existing architecture:

- Do not bypass `SessionRuntime`.
- Do not bypass `PermissionPipeline`.
- Do not write project files outside Patch Flow.
- Do not put real API keys in config, traces, checkpoints, reports, examples,
  or tests.
- Keep offline tests reproducible through explicit test doubles.

Release preparation is tracked in
[docs/release_checklist.md](docs/release_checklist.md).

## License

MIT. See [LICENSE](LICENSE).

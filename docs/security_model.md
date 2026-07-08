# Security Model

This document describes the security model for the Phase G commercial-lite
hardening version of `xcode-agent`. The project is local-first: it runs on the
developer machine, stores runtime state in the local workspace, and treats the
current workspace as the main trust boundary.

## Local-First Design

`xcode-agent` is designed to run locally. The CLI, agent runtime, trace storage,
approval storage, eval runner, and demo workflows all operate against local
files. The workspace trust boundary is the local project directory selected by
the user. There is no public remote API, hosted task queue, team account system,
or SaaS control plane in Phase G.

Production agent paths resolve a configured real model profile. Unit tests and
CI may explicitly inject `FakeLLMClient` or select the `fake` profile so they
do not require network access or real API keys.

## Workspace Trust Boundary

The workspace root is the boundary for normal project work. Workspace state is
kept under `.xcode/`, while Phase F product configuration is kept under
`.xcode-agent/`.

The agent should not treat arbitrary user paths as trusted. Workspace-scoped
commands resolve paths relative to the workspace and must not silently write
outside that boundary. The workspace boundary is enforced before command
execution.

## PathGuard And Workspace Boundary

`PathGuard` and workspace scope resolution enforce local path safety. Commands
that accept paths are evaluated before execution, and paths must remain inside
the intended workspace unless a command explicitly supports another bounded
location.

This is a hard runtime constraint, not a prompt instruction. If a path escapes
the workspace, the request is denied with a dotted error code.

## SessionRuntime

`SessionRuntime` is the central command execution path. New CLI, agent, eval,
approval, and platform flows should call commands through `SessionRuntime`
rather than directly invoking lower-level implementation objects.

This keeps permission checks, event emission, output validation, tool results,
and audit metadata on a single path.

## PermissionPipeline

`PermissionPipeline` evaluates commands before execution. It checks destructive
operations, risk level, workspace scope, current working directory, and path
inputs. High-risk or destructive commands are denied unless a higher-level
approved workflow explicitly delegates to an allowed command path.

The pipeline is enforced by `SessionRuntime`; callers should not bypass it.

## Patch Flow

Project file modifications must use the Phase B Patch Flow:

```text
patch.create -> patch.preview -> approval -> patch.apply -> audit / rollback
```

`xcode-agent` should not directly modify project files from agent output,
planning, examples, evals, or approval UI code. `patch.create` creates a patch
proposal without changing the target file. `patch.preview` displays the diff.
`patch.apply` checks the base snapshot hash and mtime before writing. If the
file changed since the patch was created, the apply step fails with
`patch.conflict` and leaves the workspace unchanged.

Patch apply and rollback operations write audit records under `.xcode/audit/`.
Phase G adds `patch.apply.lock` around apply operations. The lock is additional
concurrency protection; it does not replace hash and mtime conflict detection.

## ApprovalPolicy

`ApprovalPolicy` gates high-risk operations such as `patch.apply`. In the Phase
F CLI, `patch review` creates or reuses a pending approval request, and
`approval approve --apply` delegates to `SessionRuntime` to run `patch.apply`.

The approval CLI is not a direct file writer. Denied approvals cannot be applied,
already applied patches are handled idempotently, and stale or conflicting patch
bases fail safely.

Approval decision writes use `approval.decision.lock` to reduce concurrent
decision races.

## SandboxRunner

`SandboxRunner` is the abstraction for constrained command execution. The local
implementation is intentionally limited in Phase F and does not turn the product
into a full container orchestration system.

Sandbox profiles are part of platform configuration. They describe local
execution expectations such as read-only, no-network, and test-runner modes.

## Platform API Local-Only

The Platform API is local-only by default. It is intended for local integration
and development tooling, not for public network exposure.

The API host defaults to `127.0.0.1`. Remote hosts are rejected unless a future
phase explicitly changes that design. Phase F does not provide a public API.

## External Tools Policy

External tools and MCP-style adapters are disabled or approval-gated by default.
An external tool should not run merely because a model suggested it. If an
external tool is configured, policy still decides whether it is allowed,
requires approval, or is denied.

External tools must not bypass `SessionRuntime`, `PermissionPipeline`, or the
patch flow when they affect the workspace.

## Secrets Handling

Secrets are resolved dynamically by `SecretResolver`. API keys are read from
environment variables such as `OPENAI_API_KEY`; they are not written into
`.xcode-agent/config.toml`, `.xcode-agent/models.toml`, trace files,
checkpoints, reports, or implementation reports.

In short: API keys are read from environment variables and are not persisted by
product configuration.

`model check` is offline by default and only checks local configuration and key
presence. It does not call a provider unless `--live` is explicitly used.

Model profile output redacts API-key values. Provider errors and response
metadata are sanitized before they reach user-visible results.

## Trace Explorer And Checkpoints

Trace Explorer is read-only. It reads existing trace events and builds a
timeline; it does not mutate workspace files.

Checkpoints store run state and metadata for observability and recovery. They
must not contain API-key values or provider authorization headers.

## Phase G Reports, Recovery, And State Operations

Run report and export commands read existing `.xcode/` state only. They do not
call an LLM, do not access the network, and do not modify workspace source
files. Reports redact secrets before output.

State doctor detects corrupted trace, checkpoint, approval, patch audit, and run
state without crashing. State repair defaults to dry-run and writes a `.bak`
backup before any applied repair. Repair does not apply patches, approve
requests, deny requests, or edit workspace source files.

Interrupted run resume reloads checkpoint and pending approval state, rechecks
workspace snapshots, and does not automatically apply old patches. Stale patch
state blocks resume with an explicit error.

Workspace write locks protect write-capable runs. Read-only commands such as
run report, trace show, state doctor, lock status, and state usage can run
without a workspace write lock.

Cleanup defaults to dry-run and only removes eligible files under `.xcode/` when
`--apply` is explicit. Cleanup protects active runs, interrupted runs, pending
approval state, and patch audit history.

## EvalRunner

`EvalRunner` is for local validation. It creates or uses workspaces, runs the
agent with `FakeLLMClient`, and evaluates assertions. EvalRunner must not directly edit
source files to make a case pass.

Rule: EvalRunner must not directly edit source files.

Examples smoke tests copy demos into temporary directories before running so
example state does not pollute the repository.

## What xcode-agent Will Not Do In Phase G

Phase F does not include:

- multi-agent orchestration;
- sub-agent or teammate mechanisms;
- hosted task queues;
- team accounts;
- billing;
- public remote API;
- full Web UI, TUI, or Desktop UI;
- plugin marketplace;
- complex Docker orchestration;
- automatic internet search.

Any change to phase definitions, roadmap, deliverables, or milestone meaning
requires explicit user confirmation before implementation.

Phase H remains the future candidate for Multi-agent and Sub-agent runtime
work.

## Known Limitations

The known limitations for the Phase G local product are:

- Local sandboxing is not a replacement for a hardened container or VM.
- The local workspace owner is trusted to inspect and approve patches.
- Real model calls depend on the configured provider and the user's environment.
- Secret redaction is best-effort at product boundaries; users should still
  avoid pasting secrets into prompts, files, patch content, or issue text.
- External tools remain an integration skeleton and should be treated as
  approval-gated capabilities.
- The Platform API is local-only and not hardened for untrusted network access.

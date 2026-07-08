# 10 Phase D Planning, Skills and Context Intelligence

Phase D adds planning, skills, and context intelligence while preserving the
Phase C single-agent runtime and the Phase B safe editing kernel.

## Architecture

```text
User task
  -> Planner / TaskPlan
  -> SkillRegistry / SkillMatcher
  -> ContextAssembler v2
  -> AgentRuntime
  -> SessionRuntime
  -> PermissionPipeline
  -> controlled Command
  -> ToolResult
  -> AgentObservation
  -> CheckpointStore
```

## Planning Layer

Planning models live in `xcode_agent.planning.models`:

- `TaskPlan`
- `PlanStep`
- `PlanStatus`
- `PlanStepStatus`
- `PlanResult`
- `PlanError`

`PlanParser` parses structured JSON plans and rejects invalid plans, unknown
commands, shell-like tools, direct-write intent, empty steps, and malformed
step fields with dotted planning error codes.

`FakePlanner` supports deterministic tests by returning queued plans and
recording `PlanRequest` values. When no queued plan exists it returns a safe
fallback inspect/summarize plan.

`PlanExecutor` is a thin adapter. It does not execute tools directly; it
advances `PlanStep` state in order and delegates each step to
`AgentRuntime.run(...)` with `plan`, `selected_skills`, and
`use_context_v2=True`. Execution stops on the first failed step.

## Skill Layer

Skills are not agents and not tools. A skill is a bundle of guidance for a task
class: triggers, recommended tools, context rules, validation rules, and safety
rules.

Built-in skills:

- `pytest_fix`
- `ruff_fix`
- `compile_validation`
- `patch_edit`
- `docs_update`
- `workspace_security`

`SkillRegistry` supports register, get, list, and match. `SkillMatcher` uses
task text and recent observations for trigger matching, and plan suggested
tools for additional weighting. Recommended and validation tools must be in the
agent command allowlist.

`SkillLoader` loads validated built-in, mapping, JSON-file, and directory skill
definitions. Loading is data-only; it may emit `skill.loaded` or
`skill.rejected`, but it does not execute tools or write project files.

## Context Intelligence

ContextAssembler v2 uses:

- `ContextRetriever` for project rules, README, docs, plan summary, selected
  skills, recent observations, memory items, and available commands.
- `ContextRanker` for keyword, skill, plan, failure-context, and sticky safety
  scoring.
- `ContextCompressor` for budget-limited output and `ContextBudgetReport`.
- `ContextMemory` for lightweight recent memory supplied to retrieval.

`XCODE.md`, plan, selected skills, and command summaries are sticky context
items. Budget reports record `used_chars`, dropped items, truncated items, and
selection counts.

## AgentRuntime Integration

`AgentRuntime.run(...)` remains backward compatible. Planned runs may pass:

```python
runtime.run(
    "Fix pytest failure",
    plan=plan,
    selected_skills=skills,
    use_context_v2=True,
)
```

`AgentRuntime.run_planned(...)` matches initial skills, asks a planner for a
plan, matches skills again with plan context, and then calls `run(...)`.

Result and checkpoint metadata include:

- `plan_id`
- `current_plan_step_id`
- `selected_skill_ids`
- `context_bundle_id`
- `context_budget_report`

## Events

Phase D emits:

- `planning.plan.requested`
- `planning.plan.generated`
- `planning.plan.parsed`
- `planning.plan.failed`
- `planning.step.started`
- `planning.step.completed`
- `planning.step.failed`
- `skill.match.requested`
- `skill.matched`
- `skill.loaded`
- `skill.rejected`
- `context.v2.requested`
- `context.v2.selected`
- `context.v2.compressed`
- `context.v2.budget_applied`

Existing Phase C `agent.*`, `permission.*`, `tool.*`, and patch events remain
unchanged.

## CLI

```bash
xcode-agent agent plan "<task>"
xcode-agent agent run "<task>" --plan
xcode-agent agent skills
xcode-agent agent skills show pytest_fix
```

The CLI only parses input and delegates to planner, skill registry, and
AgentRuntime. It does not directly execute tools or write project files.

## Safety Boundaries

- Planner does not execute tools.
- Skills do not execute tools.
- ContextAssembler v2 does not write project files.
- AgentRuntime does not directly run arbitrary shell commands.
- Every tool action goes through SessionRuntime.
- PermissionPipeline remains enforced.
- File edits go through Phase B patch commands.
- Phase D does not add multi-agent, sub-agent, complex TaskGraph, deep MCP,
  Docker sandbox, TUI, web UI, or desktop UI work.
- Any roadmap, phase, deliverable, or milestone change requires explicit user
  confirmation before execution.

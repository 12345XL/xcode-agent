# 09 Phase C Single Agent Runtime

Phase C adds a single-agent task loop while preserving the safety boundaries
created in Phase A, Phase B.0, and Phase B.

## Architecture

```text
User task
  -> AgentRuntime
  -> ContextAssembler v1
  -> MessageHistory
  -> LLMClient
  -> AgentActionParser
  -> SessionRuntime
  -> PermissionPipeline
  -> controlled Command
  -> ToolResult
  -> AgentObservation
  -> CheckpointStore
```

## Modules

- `xcode_agent.agent.state`: explicit AgentStatus state machine.
- `xcode_agent.agent.actions`: AgentTask, AgentRun, and AgentAction.
- `xcode_agent.agent.observations`: AgentObservation from ToolResult.
- `xcode_agent.agent.history`: bounded MessageHistory for LLM messages.
- `xcode_agent.agent.parser`: JSON action parsing and command allowlist.
- `xcode_agent.agent.checkpoint`: AgentCheckpoint and CheckpointStore.
- `xcode_agent.agent.runtime`: AgentRuntime MVP.
- `xcode_agent.llm`: provider-neutral LLM abstractions and test fake.
- `xcode_agent.commands.dev`: git.diff, run.compileall, run.pytest, run.ruff.

## Safety Boundaries

- AgentRuntime does not directly write project files.
- AgentRuntime does not directly run arbitrary shell commands.
- Every tool action goes through SessionRuntime.
- PermissionPipeline remains enforced for workspace, cwd, and path checks.
- Source file edits go through Phase B patch commands.
- LLM output is inert text until AgentActionParser validates it.
- max_steps stops runaway loops.
- Checkpoints make progress inspectable under `.xcode/checkpoints`.

## Commands

```bash
xcode-agent agent run "<task>"
xcode-agent agent status <run_id>
xcode-agent /fix "<task>"
xcode-agent /test
xcode-agent /status <run_id>
```

The CLI only parses user input and delegates to AgentRuntime. It does not
directly execute tools.

## Not In Phase C

Phase C does not implement multi-agent orchestration, sub-agents, advanced task
planning, skills intelligence, deep MCP integration, Docker sandboxing, TUI, or
web/desktop UI. Those remain future Phase D or Phase E work unless the user
explicitly confirms a roadmap change.

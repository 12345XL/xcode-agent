# 02 Runtime Protocol

## 为什么需要 Runtime Protocol

成熟 Code Agent 不能只是一个 `while True` 主循环。它需要可观察、可回放、可暂停、可扩展的运行协议。

Phase A 先定义基础协议，不实现 LLM Agent 主循环。Phase B 在此基础上引入
命令级 `SessionRuntime`，把命令解析、权限管道、执行器、输出验证和事件总线串成
可测试的执行生命周期。

## 关键 ID

Xcode 内部所有事件都应该带上稳定 ID：

| ID | 说明 |
|---|---|
| `session_id` | 一次会话 |
| `trace_id` | 一条运行轨迹 |
| `turn_id` | 一轮用户输入 / Agent 响应 |
| `agent_id` | Agent 身份，Phase A 默认为 `orchestrator` |
| `tool_call_id` | 一次工具调用 |
| `event_id` | 单个事件 |

## RuntimeEvent

事件最小结构：

```json
{
  "event_id": "evt_...",
  "event_type": "tool.started",
  "timestamp": "2026-06-06T00:00:00Z",
  "level": "info",
  "session_id": "ses_...",
  "trace_id": "trc_...",
  "turn_id": "turn_...",
  "tool_call_id": "tcall_...",
  "agent_id": "orchestrator",
  "payload": {}
}
```

`turn_id` 和 `tool_call_id` 是可选顶层字段。ToolRuntime 在执行 `ToolCall`
时会贯穿 `tool_call_id`；调用方或 `ToolCall` 提供 `turn_id` 时，相关事件也会带上
同一个 `turn_id`。

Phase B 的 `SessionRuntime` 会为每次命令执行创建 `turn_id`，并保证命令级
`ToolResult.metadata` 和所有 Phase B `EventBus` 事件都携带该 `turn_id`。

## Phase A.1 事件类型

- `workspace.initialized`
- `tool.registered`
- `tool.started`
- `tool.validation_failed`
- `tool.finished`
- `tool.failed`
- `tool.timeout`
- `tool.result_truncated`
- `permission.decided`
- `permission.denied`
- `trace.created`
- `config.loaded`
- `command.started`
- `command.finished`
- `command.failed`

## ToolRuntime 执行管线

```text
ToolCall
  ↓
ToolRegistry.resolve
  ↓
Runtime input_schema validation
  ↓
Tool.validate_input
  ↓
PermissionPolicy.decide
  ↓
HITL.resolve
  ↓
Tool.call with timeout_seconds
  ↓
Runtime output_schema validation
  ↓
Runtime result_size_limit enforcement
  ↓
ToolResult
```

Schema 校验失败、权限拒绝、超时、工具异常都会返回 `ok=false` 的标准
`ToolResult`，并写入对应事件。结果超过 `result_size_limit` 时会截断，并在
metadata 中记录 `truncated`、`original_size_chars` 和 `limit_chars`。

## Command Protocol

Phase A.1 的 CLI 通过 `CommandRegistry` 分发业务命令。Command 至少包含：

| 字段 | 说明 |
|---|---|
| `name` | 命令名，例如 `doctor`、`workspace.info`、`tool.list` |
| `description` | 命令说明 |
| `requires_workspace` | 是否需要项目工作区 |
| `risk_level` | 命令风险等级 |
| `execute(...)` | 命令执行入口 |

Registry 执行命令时会发出 `command.started`、`command.finished`；异常会发出
`command.failed`。

Phase A.1 的 CommandRegistry 只负责统一分发和生命周期事件。`requires_workspace`
和 `risk_level` 已经是 Command 协议字段，但当前不会像 ToolRuntime 一样执行命令级
PermissionPolicy。后续命令如果引入写入、删除、回滚、memory/task 变更等副作用，
必须把 CommandRegistry 接入权限策略或复用 ToolRuntime 的权限管线。

## Phase B 命令执行管线

```text
SessionRuntime
  ↓
CommandRegistry.resolve
  ↓
ExecutionContext
  ↓
PermissionPipeline
  ↓
ToolExecutor
  ↓
OutputValidator validates ToolResult.content
  ↓
ToolResultFactory
```

Phase B 的 CommandRegistry 仍只负责注册、查找和兼容的旧执行入口；权限判断由
`PermissionPipeline` 负责，运行时异常由 `ToolExecutor` 映射为 `tool.failed`，
输出 schema 失败由 `OutputValidator` 映射为 `validation.failed`。

`CommandRegistry.execute()` is retained for compatibility only. Production and
new command execution should use `SessionRuntime`.

## Phase B 事件类型

- `session.started`
- `command.received`
- `command.resolved`
- `command.not_found`
- `permission.requested`
- `permission.allowed`
- `permission.denied`
- `tool.started`
- `tool.succeeded`
- `tool.failed`
- `validation.started`
- `validation.succeeded`
- `validation.failed`
- `result.created`
- `session.finished`

## Phase B Safe Editing 事件类型

- `patch.snapshot.created`
- `patch.create.started`
- `patch.created`
- `patch.create.failed`
- `patch.diff.generated`
- `patch.apply.started`
- `patch.applied`
- `patch.apply.failed`
- `patch.rollback.started`
- `patch.rolled_back`
- `patch.rollback.failed`
- `patch.audit.recorded`

编辑事件必须携带 `turn_id`，并在可用时携带 `patch_id`、`record_id` 和
`relative_path`。失败事件必须携带 dotted `error_code`。

## Phase C 预留事件类型

- `agent.started`
- `agent.step.started`
- `llm.request.started`
- `llm.response.delta`
- `tool.call.proposed`
- `checkpoint.saved`
- `context.assembled`

## 要求

1. 事件必须可 JSON 序列化。
2. 事件必须追加写入，不应原地修改。
3. 事件不得包含 API key、`.env` 内容或未脱敏 secret。
4. UI 不应直接依赖内部对象，应消费事件。

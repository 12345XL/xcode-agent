# 03 Event Protocol

## 事件流原则

事件流是 Xcode 的审计主干。所有关键操作都应通过 EventStream 产生结构化事件。

## EventStream 接口

Phase A 的 EventStream 只需要三个能力：

```text
emit(event_type, payload, level="info", turn_id=None, tool_call_id=None)
read_all()
path
```

后续可以扩展：

- 实时订阅；
- WebSocket 推送；
- Trace 回放；
- 事件过滤；
- 事件压缩；
- 事件脱敏。

## 事件等级

| level | 用途 |
|---|---|
| `debug` | 调试信息 |
| `info` | 正常状态 |
| `warning` | 可恢复问题 |
| `error` | 操作失败 |

## 文件位置

项目级 Trace 推荐写入：

```text
PROJECT/.xcode/traces/<trace_id>.jsonl
```

全局 CLI 或 doctor 事件可写入：

```text
~/.xcode-agent/logs/
```

Phase A 默认只写项目级 trace。

## Phase A.1 事件约定

事件是追加写入的 JSONL。所有事件都会包含 `event_id`、`timestamp`、
`session_id`、`trace_id`、`agent_id`，工具相关事件还应包含 `tool_call_id`；
如果调用方提供了 `turn_id`，同一轮工具事件必须携带相同 `turn_id`。

关键事件：

| 事件 | 触发点 |
|---|---|
| `trace.created` | `TraceStore.open_stream()` 创建新 trace |
| `config.loaded` | ConfigStore 读取项目配置 |
| `tool.registered` | ToolRegistry 注册工具，可选绑定 EventStream |
| `tool.started` | ToolRuntime 开始处理 ToolCall |
| `tool.validation_failed` | input_schema 或工具自定义输入校验失败 |
| `permission.decided` | PermissionPolicy 给出 allow / ask / deny |
| `permission.denied` | HITL 或安全策略拒绝执行 |
| `tool.finished` | 工具返回 ToolResult |
| `tool.failed` | 工具执行异常或缺少 workspace |
| `tool.timeout` | 工具超过 `timeout_seconds` |
| `tool.result_truncated` | 结果超过 `result_size_limit` 并被截断 |
| `command.started` | CommandRegistry 开始执行命令 |
| `command.finished` | CommandRegistry 完成命令 |
| `command.failed` | 命令执行异常 |

# 04 Tool Protocol

## Tool 不是普通函数

Xcode 的 Tool 是一个完整生命周期对象，不只是 `handler(input)`。

## ToolDefinition

一个 Tool 至少包含：

| 字段 | 说明 |
|---|---|
| `name` | 工具名，全局唯一 |
| `description` | 给人类和模型的说明 |
| `input_schema` | 输入 JSON Schema |
| `output_schema` | 输出 JSON Schema |
| `risk_level` | `low / medium / high / critical` |
| `is_read_only` | 是否只读 |
| `is_concurrency_safe` | 是否可并发 |
| `is_destructive` | 是否破坏性 |
| `requires_workspace` | 是否必须依赖工作区 |
| `timeout_seconds` | 超时 |
| `result_size_limit` | 结果大小限制 |
| `search_hint` | 后续 ToolSearch 用 |

## Tool 生命周期

```text
ToolCall
  ↓
ToolRegistry.resolve
  ↓
Runtime validate input_schema
  ↓
Tool.validate_input
  ↓
PermissionPolicy.decide
  ↓
HITL.resolve
  ↓
Tool.call with timeout_seconds
  ↓
Runtime validate output_schema
  ↓
Runtime enforce result_size_limit
  ↓
ToolResult
```

Phase A.1 内置一个最小 JSON Schema 校验器，支持：

- `type: object`
- `required`
- `properties`
- `additionalProperties: false`
- 基础类型：`string`、`integer`、`number`、`boolean`、`array`、`object`

`output_schema` 已接入 Runtime 出口。Phase A.1 明确定义：
`output_schema` 校验的是 `ToolResult.content`，也就是模型可见的工具内容；
它不是完整 `ToolResult` 的 schema，不校验 `name`、`ok` 或 `metadata`。
metadata 仍保持灵活，以便承载审计字段。

如果工具结果超过 `result_size_limit`，Runtime 会截断结果并发出
`tool.result_truncated` 事件。截断 metadata 包含 `truncated`、
`original_size_chars`、`limit_chars`。

## Phase A 工具

Phase A 只实现只读工具：

- `FileRead`
- `FileSearch`
- `ContentSearch`

### FileRead

`FileRead` 支持 `path`、`encoding`、`offset`、`limit`、`max_bytes`。默认不会对
超过 `max_bytes` 的文件做全文读取，而是返回局部内容并标记：

- `size_bytes`
- `mtime_ns`
- `content_hash`
- `is_binary`
- `encoding`
- `is_partial`
- `offset`
- `limit`
- `truncated`

二进制文件和解码失败会返回 `ok=false` 的 ToolResult。

### FileSearch

`FileSearch` 支持 `pattern` 和 `limit`，默认通过 PathGuard 跳过 `.git`、
`.xcode`、`.env` 等禁止路径，并返回 `truncated` 和 `skipped`。

### ContentSearch

`ContentSearch` 支持 `query`、`pattern`、`limit`、`max_files`、
`max_bytes_per_file`。它会跳过二进制文件、大文件和 PathGuard 禁止路径，并在
metadata 中返回：

- `searched_files`
- `matched_files`
- `skipped_files`
- `skipped_reasons`
- `truncated`

Phase A 不实现：

- `FileEdit`
- `RunCommand`
- `MCPTool`

这些需要等 PermissionPolicy 和 PatchTransaction 更完善后再加。

# 01 Architecture

## Phase A 架构概览

```text
用户 / CLI
  ↓
CommandRegistry
  ↓
Workspace / Config / ToolRuntime
  ↓
EventStream + TraceStore
  ↓
PROJECT/.xcode/
```

## 模块职责

| 模块 | 职责 |
|---|---|
| `core` | ID、事件、错误、事件流、公共运行类型 |
| `workspace` | 工作区初始化、路径守卫、目录布局、文件快照 |
| `storage` | JSONL 存储、Trace 存储、配置存储 |
| `policy` | `allow / ask / deny` 权限决策、HITL 接口 |
| `tools` | Tool 协议、注册表、执行管道、只读工具 |
| `commands` | CLI / Slash command 的对象模型 |
| `context` | 后续 Agent Runtime 的上下文装配骨架 |

## 核心数据流

### CLI 命令流

```text
xcode-agent init .
  ↓
commands.InitCommand
  ↓
Workspace.init()
  ↓
创建 PROJECT/.xcode/
  ↓
EventStream 记录 workspace.initialized
```

### 工具执行流

```text
ToolRuntime.run(tool_name, input)
  ↓
ToolRegistry.resolve()
  ↓
Tool.validate_input()
  ↓
PermissionPolicy.decide()
  ↓
Tool.call()
  ↓
TraceStore.append()
  ↓
返回 ToolResult
```

## 后续扩展边界

- Phase B 在 `workspace` + `tools` 上加入 PatchTransaction；
- Phase C 在 `agents` + `llm` 上加入单 Agent Runtime；
- Phase D 在 `planning` + `skills` + `memory` 上加入规划和项目智能；
- Phase E 在 `mcp` + `sandbox` + `server` 上加入平台化能力。

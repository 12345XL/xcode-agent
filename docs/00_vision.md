# 00 Vision

## 定位

Xcode Agent 是一个本地优先、可审计、可扩展的 Code Agent 框架。它不是一个简单聊天机器人，而是一个围绕工程项目执行受控操作的 Agent Runtime。

## Phase A 目标

Phase A 的目标不是做“智能”，而是做“地基”：

- 统一 Workspace 模型；
- 统一 Event Stream；
- 统一 Tool 生命周期；
- 统一 Permission 决策；
- 统一 Trace 记录；
- 给后续 Agent Runtime 留出稳定接口。

## 设计原则

### 1. 先协议，后功能

Xcode 首先定义运行协议，而不是先堆工具。后续 LLM、MCP、多 Agent、桌面端都必须复用这些协议。

### 2. 所有副作用必须经过 ToolRuntime

Agent 不允许直接读写项目文件，不允许直接执行命令。所有能力都必须注册为 Tool，并经过 ToolRuntime。

### 3. 权限是硬约束，不是 Prompt 建议

危险操作不能依赖模型自觉。ToolRuntime 必须调用 PermissionPolicy 做 `allow / ask / deny` 决策。

### 4. 事件流优先

每一个关键动作都应该产生结构化事件。事件是 Trace、审计、回放、TUI、桌面端、调试的共同基础。

### 5. UI 只是外壳

CLI、TUI、Web UI、Desktop UI 都不应该拥有 Agent 核心逻辑。它们只消费事件、发送命令、展示结果。

## 非目标

Phase A 不做：

- LLM Provider；
- Agent 主循环；
- 文件写入；
- PatchTransaction；
- 多 Agent；
- MCP；
- Sandbox；
- TUI。


# Phase A 到 Phase G 通俗说明

本文用比较直白的语言说明 `xcode-agent` 从 Phase A 到 Phase G 分别做了什么、完成了哪些功能、用了哪些技术，以及这些阶段之间是什么关系。

`xcode-agent` 不是 Apple Xcode。它是一个本地优先的 code-agent 项目：目标是让一个 Agent 在本地项目里安全地读代码、规划任务、调用工具、生成补丁、跑测试、记录过程，并且在长期使用时能诊断、恢复和清理状态。

## 一句话总览

| 阶段 | 通俗理解 | 核心结果 |
|---|---|---|
| Phase A | 先打地基 | 定义 workspace、工具、权限、事件、trace 等基础协议 |
| Phase B.0 | 把命令执行管起来 | 引入 `SessionRuntime`、`PermissionPipeline`、`EventBus` 等命令执行主链路 |
| Phase B | 让文件修改变安全 | 建立 patch 创建、预览、应用、回滚、审计机制 |
| Phase C | 让单个 Agent 跑起来 | 加入 LLM 抽象、消息历史、动作解析、Agent 循环和 checkpoint |
| Phase D | 让 Agent 会规划、会选技能、会挑上下文 | 加入 plan、skill、context intelligence v2 |
| Phase E | 把系统做成平台层 | 加入配置、workspace 管理、sandbox 抽象、approval、本地 API、eval、trace 查看 |
| Phase F | 把项目做成开源 MVP | 加入真实模型配置、安装体验、初始化、审批 CLI、examples、CI、文档和发布准备 |
| Phase G | 把本地产品做得更可靠 | 加入 run report、状态修复、恢复、锁、清理、诊断和运维文档 |

可以把它理解成盖楼：

```text
G: 长期使用、恢复、诊断、清理、锁和报告
F: 安装、配置、真实模型、demo、CI、安全文档
E: 平台配置、本地 API、审批、sandbox、eval、trace 工具
D: 规划、技能、上下文智能
C: 单 Agent 执行循环
B: 安全编辑内核
B.0: 命令执行内核
A: 协议、workspace、工具、权限、事件、trace 地基
```

## 项目主链路

最终项目的主要调用路径大致是：

```text
用户 / CLI / 本地 API
  -> AgentRuntime / PlanExecutor
  -> SessionRuntime
  -> PermissionPipeline
  -> ToolExecutor / SandboxRunner
  -> ToolResult
  -> EventBus / Trace / Checkpoint
```

文件修改的安全链路是：

```text
patch.create
  -> patch.preview
  -> approval
  -> patch.apply
  -> audit / rollback
```

后面的阶段都不能绕过这两条链路。也就是说，越往后功能越多，但底层安全边界没有被推翻。

## Phase A: Core Protocol Foundation

### 做了什么

Phase A 的目标不是让 Agent 变聪明，而是先把系统的地基搭好。它定义了项目要怎样认识一个 workspace、怎样描述一个工具、怎样记录事件、怎样保存 trace、怎样判断权限。

### 完成的功能

- 建立 Python 项目骨架和 CLI 基础。
- 定义 workspace 概念，所有项目操作都必须在 workspace root 以内。
- 建立 `PathGuard`，阻止访问 workspace 外路径、`.git`、`.env` 等敏感位置。
- 定义工具协议，包括输入 schema、输出 schema、风险等级、是否只读、是否破坏性等。
- 实现只读工具，例如文件读取、文件搜索、内容搜索。
- 建立 `ToolRuntime`，让工具调用统一经过注册、校验、权限判断、执行、结果校验和事件记录。
- 建立事件流和 trace 记录，让关键动作可追踪。
- 建立基础权限模型：`allow`、`ask`、`deny`。
- 留出早期 `ContextAssembler` 骨架，为后续 Agent 上下文准备做铺垫。

### 用到的技术

- Python 标准库为主。
- CLI 命令分发。
- JSON / JSONL 状态记录。
- JSON Schema 风格的输入输出校验。
- 文件 hash、mtime、路径解析等本地文件安全技术。
- 结构化事件和 trace。

### 和后续阶段的关系

Phase A 是所有后续阶段的地基。Phase B 的命令执行、Phase C 的 Agent、Phase D 的规划、Phase E 的平台能力都要复用 Phase A 的 workspace、工具协议、权限模型和事件基础。

## Phase B.0: Runtime Foundation

### 做了什么

Phase B.0 把“一次命令怎么被安全执行”这件事独立成一条清晰的运行链路。它让命令执行不再是零散函数调用，而是变成可观察、可测试、可扩展的生命周期。

### 完成的功能

- 引入 `SessionRuntime`，作为命令级执行入口。
- 引入 `ExecutionContext`，为每次执行保存统一上下文，例如 workspace、turn id、命令名、权限状态等。
- 引入 `PermissionPipeline`，集中处理权限判断。
- 引入 `WorkspaceScopeResolver`，统一判断路径是否属于当前 workspace。
- 引入 `ToolExecutor`，统一调用工具并处理异常、超时和返回值。
- 引入 `OutputValidator`，校验工具输出是否符合预期结构。
- 引入 `EventBus`，让命令执行过程产生标准事件。
- 统一错误码风格，使用 dotted error code，例如 `permission.denied`。

### 用到的技术

- 分层运行时架构。
- dataclass 风格的数据模型。
- 命令注册表和执行上下文。
- 权限管线。
- 结构化错误码。
- 事件总线。

### 和后续阶段的关系

Phase B.0 是“执行主干”。后续 Agent、Planner、Platform API、External Tool、Approval Apply 等高级能力，都必须通过 `SessionRuntime` 和 `PermissionPipeline` 落地执行。

## Phase B: Safe Editing Kernel

### 做了什么

Phase B 解决的是最关键的问题：Agent 怎样安全地修改文件。

它没有让系统直接写文件，而是要求所有修改都先生成 patch、预览 diff、检查文件是否变化，再应用，并记录审计信息。

### 完成的功能

- 实现 `FileSnapshot`，记录文件内容、hash、mtime、是否局部读取等信息。
- 实现 patch 创建、预览、应用和回滚。
- 实现 `PatchTransaction`，把文件修改变成可审计的事务。
- 实现 `DiffPreview`，写入前可看 unified diff。
- 实现 `PatchStore`，保存 patch 文件。
- 实现 `PatchAuditStore`，记录 patch 审计日志。
- 阻止用局部读取或 metadata-only snapshot 修改文件。
- 如果文件的 hash 或 mtime 已经变化，拒绝应用 patch，避免覆盖用户改动。
- 支持 rollback，尽量恢复 patch 前的原始内容。

### 用到的技术

- 文件快照。
- SHA-256 / mtime 冲突检测。
- unified diff。
- JSON patch 记录。
- JSONL 审计日志。
- 事务式编辑思想。

### 和后续阶段的关系

Phase B 是整个项目的安全编辑底座。Phase C 的 Agent、Phase D 的 Planner、Phase E 的 Platform API、Phase F 的审批 CLI、Phase G 的恢复和锁，都不能直接写源文件，只能走 Phase B 的 patch flow。

## Phase C: Single Agent Runtime

### 做了什么

Phase C 让项目从“能安全调用工具和修改文件”升级为“一个单 Agent 可以围绕开发任务循环工作”。

也就是用户给一个任务，Agent 可以读上下文、请求模型、解析模型动作、调用工具、观察结果、继续下一步，最后总结。

### 完成的功能

- 建立 `AgentRuntime` 单 Agent 执行循环。
- 定义 Agent 状态机和数据模型。
- 引入 `LLMClient` 抽象。
- 保留 `FakeLLMClient`，用于离线测试、demo 和 CI。
- 加入 OpenAI-compatible adapter skeleton，为真实模型接入预留。
- 建立 `AgentActionParser`，解析模型输出的结构化动作。
- 建立 `MessageHistory`，管理模型上下文历史。
- 建立 `ContextAssembler v1`，优先读取 `XCODE.md` 等项目规则。
- 建立 `AgentCheckpoint` 和 `CheckpointStore`，记录运行中间状态。
- 加入开发命令，例如 `git.diff`、`run.compileall`、`run.pytest`、`run.ruff`。
- 增加 CLI 入口，例如 agent run/status。
- 证明 Agent 的文件修改仍然走 Phase B patch flow。

### 用到的技术

- 单 Agent event loop。
- LLM client 抽象。
- fake model 测试桩。
- JSON 动作解析和 command allowlist。
- 消息历史。
- checkpoint 持久化。
- CLI 命令扩展。

### 和前后阶段的关系

Phase C 站在 A、B.0、B 之上。它自己不直接操作文件，也不直接绕过权限，而是让 Agent 通过 `SessionRuntime` 调工具，通过 Phase B patch flow 修改文件。Phase D 则在 Phase C 的单 Agent 循环上增加规划、技能和上下文智能。

## Phase D: Planning, Skills and Context Intelligence

### 做了什么

Phase D 让 Agent 不只是“能跑”，而是“先想一想再跑”。它给 Agent 增加三类能力：规划任务、选择技能、组装更合适的上下文。

### 完成的功能

- 定义 `TaskPlan`、`PlanStep`、`PlanStatus`、`PlanStepStatus`。
- 引入 Planner 抽象和 `FakePlanner`。
- 引入 `PlanParser`，把计划解析成结构化步骤。
- 引入 `PlanExecutor`，按顺序推进计划步骤，失败时停止。
- 建立 Skill 模型、SkillRegistry、SkillMatcher 和内置技能。
- 技能可以推荐工具、上下文规则、验证规则和安全规则，但不能直接执行工具。
- 建立 `ContextAssembler v2`。
- 引入 ContextRetriever、ContextRanker、ContextCompressor。
- 引入 `ContextBudgetReport`，让上下文选择有预算意识。
- AgentRuntime 支持计划和技能元数据。
- 增加 CLI：`agent plan`、`agent skills`、`agent run --plan`。
- 增加 planning、skill、context v2 事件。
- checkpoint 保存 Phase D 元数据，例如 plan id、当前步骤、选中技能、上下文 bundle 等。

### 用到的技术

- 计划数据模型。
- planner protocol。
- skill registry / matcher。
- 上下文检索、排序、压缩。
- budget report。
- 结构化事件。
- checkpoint metadata。

### 和前后阶段的关系

Phase D 不替代 Phase C，而是在 Phase C 前面和旁边加智能层：

```text
用户任务
  -> Planner 生成计划
  -> SkillMatcher 选择技能
  -> ContextAssembler v2 组装上下文
  -> AgentRuntime 执行
  -> SessionRuntime 安全调用工具
  -> Patch Flow 安全修改文件
```

它没有做多 Agent，也没有做复杂 DAG 调度。那些被明确留到未来阶段。

## Phase E: Advanced Platform

### 做了什么

Phase E 把已有的本地 Agent Runtime 做成更像“平台”的结构。它不是重写 Agent，而是在 A-D 之上增加配置、workspace 管理、sandbox 抽象、审批系统、本地 API、评估和可观测工具。

### 完成的功能

- 建立 `PlatformConfig` 和 profiles，用来管理平台、安全策略、sandbox、API、eval 等配置。
- 建立 `WorkspaceManager`，支持 workspace 注册、列表、查看和 dry-run 清理。
- 建立 `SandboxRunner` 抽象和本地 sandbox 实现。
- 建立 `ApprovalPolicy`、ApprovalStore 和审批流程。
- 建立 local-only 的 Platform API v1。
- 建立 ExternalToolAdapter / MCPToolAdapter skeleton。
- 建立 EvalRunner 和报告能力。
- 建立 Trace Explorer CLI。
- 建立 Checkpoint Inspector。
- 增加平台集成测试。

### 用到的技术

- 配置 profile。
- 本地 API service 抽象。
- sandbox 抽象层。
- approval policy。
- eval harness。
- trace / checkpoint 只读检查工具。
- 本地优先平台化架构。

### 和前后阶段的关系

Phase E 复用 A-D 的能力，并把它们包装成平台层。它仍然要求：

- 工具执行走 `SessionRuntime`。
- 权限检查走 `PermissionPipeline`。
- 文件修改走 Phase B patch flow。
- Platform API 只能 local-only，不能变成公网 API。
- EvalRunner 不能直接修改源码。
- Trace Explorer 和 Checkpoint Inspector 保持只读。

Phase F 在 Phase E 的基础上做产品化，让别人能安装、配置和使用。

## Phase F: Open Source MVP Productization

### 做了什么

Phase F 的重点不是继续增加 Agent 内部能力，而是把项目变成一个别人能 clone、安装、初始化、配置、跑 demo、看懂安全边界的开源 MVP。

### 完成的功能

- 加入真实 LLM 接入的基础能力，使用 OpenAI-compatible transport。
- 保留 `fake` model profile，继续支持离线测试、demo 和 CI。
- 引入 `.xcode-agent/` 产品配置目录。
- 引入 model profiles，例如 provider、base_url、model、api_key_env。
- API key 通过环境变量读取，不写入仓库配置。
- 增加 secrets redaction，避免 CLI、trace、checkpoint、report 泄露密钥。
- 完善 `pyproject.toml` 包元数据和 editable install 支持。
- 增加 `xcode-agent --version` / `version`。
- 增加 first-run `xcode-agent init` 模板和 strict doctor checks。
- 增加交互式 approval 和 patch review CLI。
- `approval approve --apply` 通过 `SessionRuntime` 调用 `patch.apply`，而不是直接写文件。
- 增加 examples / demo projects。
- 增加 GitHub Actions CI、release checklist。
- 增加 security model 文档。
- 打磨 README 和开源使用说明。
- 增加完整 Phase F 产品集成验收覆盖。

### 用到的技术

- Python packaging。
- `pyproject.toml`。
- model profile 配置。
- 环境变量 secret resolver。
- OpenAI-compatible client 抽象。
- CLI init / config / model / approval 命令。
- pytest、ruff、compileall。
- GitHub Actions。
- 文档化安全模型。

### 和前后阶段的关系

Phase F 让 A-E 变成一个开源 MVP 产品。它没有改变底层执行链路，也没有引入 SaaS、完整 UI、多 Agent、插件市场或自动联网搜索。Phase G 则在 Phase F 的产品化基础上继续补“长期使用可靠性”。

## Phase G: Commercial-lite Hardening

### 做了什么

Phase G 关注的不是新智能，而是长期真实使用时的可靠性。

通俗地说，Phase F 解决“能不能安装、配置、跑起来”，Phase G 解决“跑久了坏了怎么办、状态乱了怎么办、并发写入怎么办、trace 太多怎么办、怎么导出报告排查问题”。

### 完成的功能

- 增加 run report，汇总 trace、checkpoint、patch audit、approval、eval 等信息。
- 支持 run report export，便于本地排查和审计。
- 增加 state doctor，检查 checkpoint、trace、approval、patch audit、run state 是否损坏。
- 增加 state repair，默认 dry-run，修复前备份。
- 增加 redacted state export，导出排查包时脱敏 secret。
- 增加 interrupted run status、abandon 和保守 resume。
- 增加 workspace write lock。
- 增加 patch apply lock。
- 增加 approval decision lock。
- 增加 lock status 和 stale lock release。
- 增加 state usage、trace cleanup、checkpoint cleanup、state cleanup。
- 增加 protected item handling 和 cleanup report。
- 增强 doctor diagnostics，覆盖 state、security、locks、usage。
- 增加 Phase G reliability integration tests。
- 增加 operational docs、troubleshooting、recovery、cleanup、concurrency 等文档。

### 用到的技术

- 本地状态巡检。
- dry-run 修复。
- 修复前备份。
- 脱敏导出。
- 文件锁 / 状态锁。
- stale lock 检测和释放。
- retention cleanup。
- 运行报告聚合。
- 可靠性集成测试。

### 和前后阶段的关系

Phase G 只在原有链路外层增加报告、恢复、锁、诊断和清理能力，不绕过 A-F 的安全规则。

它继续保持：

- 工具执行必须经过 `SessionRuntime`。
- 权限检查必须经过 `PermissionPipeline`。
- 文件修改必须经过 Phase B patch flow。
- `patch.apply` 仍受 approval gate 保护。
- repair 和 cleanup 默认 dry-run。
- secrets 不写入日志、trace、checkpoint、report 或 debug bundle。
- fake model 继续用于测试和 examples。
- Platform API 继续 local-only。

## 阶段之间的关系

### 1. 后面的阶段是叠加，不是推翻

每个阶段都站在前一个阶段之上：

```text
A 定协议
B.0 管执行
B 管编辑
C 跑 Agent
D 加计划和上下文智能
E 做平台封装
F 做开源产品化
G 做可靠性和运维硬化
```

### 2. 安全链路一直没变

项目最重要的安全原则是：高级能力不能绕过低级安全边界。

比如：

- Agent 不能直接写文件。
- Planner 不能直接写文件。
- Skill 不能直接执行工具。
- Platform API 不能直接改 workspace。
- EvalRunner 不能直接改源码。
- Recovery 不能自动应用旧 patch。

### 3. 核心能力逐层变强

| 能力 | 最早出现 | 后续如何增强 |
|---|---|---|
| workspace 安全边界 | A | B.0 进入权限管线，E/G 进入平台和诊断 |
| 工具调用 | A | B.0 统一命令执行，C/D/E/F/G 都复用 |
| 文件修改 | B | F 增加 approval CLI，G 增加 lock 和恢复 |
| Agent 循环 | C | D 增加计划、技能、上下文，F 增加真实模型配置 |
| 可观测性 | A | C checkpoint，E trace explorer，G run report 和 doctor |
| 配置 | A/E | F 做产品配置和 secrets，G 做安全诊断 |
| 稳定性 | B 起步 | G 系统补齐锁、修复、清理、恢复和报告 |

## 用到的主要技术栈

- 语言：Python 3.12+。
- 包管理和发布：`pyproject.toml`、editable install、console script。
- 测试和质量：pytest、ruff、compileall。
- CLI：`xcode-agent` 命令行入口。
- 数据格式：JSON、JSONL、TOML、Markdown。
- 本地状态：`.xcode/` 保存 trace、checkpoint、patch、audit、approval、run state 等。
- 产品配置：`.xcode-agent/` 保存 config 和 model profiles。
- 模型接入：LLMClient 抽象、FakeLLMClient、OpenAI-compatible client。
- 安全编辑：FileSnapshot、SHA-256、mtime、unified diff、patch audit、rollback。
- 权限控制：PermissionPolicy、PermissionPipeline、ApprovalPolicy。
- 可观测性：EventBus、TraceStore、CheckpointStore、RunReport。
- 可靠性：state doctor、state repair、backup、redacted export、locks、cleanup。
- CI 和开源准备：GitHub Actions、release checklist、README、security model。

## 最终完成状态

截至当前项目状态：

- Phase A 到 Phase E 已完成并保留。
- Phase F Open Source MVP Productization 已完成并保留。
- Phase G Commercial-lite Hardening 已完成。
- README 中当前状态为 `Commercial-lite Hardening complete / Phase G`。
- 未来候选 Phase H 是 Multi-agent 和 Sub-agent runtime，但尚未开始。

## 最后用一句话总结

这个项目从 A 到 G 的演进路线是：

```text
先把本地 code-agent 的安全地基搭稳，
再让它能安全执行命令和修改文件，
再让单 Agent 跑起来，
再让它会规划、会选技能、会整理上下文，
再把它封装成平台，
再做成别人能安装使用的开源 MVP，
最后补齐长期本地使用所需的恢复、诊断、锁、清理和报告能力。
```

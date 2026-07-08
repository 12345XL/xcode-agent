# 05 Permission Model

## 目标

权限系统的目标是把安全规则变成硬约束，而不是 Prompt 建议。

## 决策三态

| 决策 | 含义 |
|---|---|
| `allow` | 可直接执行 |
| `ask` | 需要用户确认 |
| `deny` | 直接拒绝 |

## RiskLevel

| 等级 | 示例 |
|---|---|
| `low` | 读取普通项目文件、搜索文件 |
| `medium` | 读取敏感路径、访问大文件 |
| `high` | 写文件、安装依赖、运行命令 |
| `critical` | 删除文件、改 `.git`、泄露密钥风险 |

## Phase A 默认策略

Phase A 默认允许：

- `FileRead`
- `FileSearch`
- `ContentSearch`

Phase A 默认拒绝：

- 工作区外路径；
- `.env`；
- `.git` 内部路径；
- 文件写入；
- 命令执行。

## HITL

Phase A 只定义 HITL 接口，不做交互式审批。遇到 `ask` 时，CLI 默认拒绝。后续 TUI / Desktop 可接入审批 UI。

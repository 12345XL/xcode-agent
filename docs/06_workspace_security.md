# 06 Workspace Security

## Workspace 是安全边界

Xcode 的所有项目操作必须位于 Workspace root 内。

## PathGuard 不变量

1. 所有路径必须解析为绝对路径。
2. 路径必须位于 workspace root 下。
3. 默认拒绝访问 `.git` 内部。
4. 默认拒绝访问 `.xcode` 内部的敏感状态文件，除非工具明确允许。
5. 默认拒绝读取 `.env`、`.env.*`。
6. 对 symlink 必须解析真实路径后再判断。

## 工作区布局

```text
PROJECT/.xcode/
├─ checkpoints/
├─ transcripts/
├─ memory/
├─ tasks/
├─ traces/
├─ patches/
├─ audit/
└─ config.toml
```

## Phase A 行为

`xcode-agent init .` 会创建 `.xcode/` 基础目录，并生成默认配置。

`xcode-agent workspace info .` 会输出工作区路径和状态目录。

# 07 Patch Transaction

## Phase B Safe Editing Kernel

Phase B 实现 PatchTransaction，但仍禁止绕过事务系统直接写文件。所有编辑必须先生成 patch 和 diff，再经过 hash / mtime / snapshot 校验后应用。

## 为什么不是直接 FileEdit

直接写文件的问题：

- 不容易预览；
- 不容易回滚；
- 不容易审计；
- 不容易做 HITL；
- 不容易做并发控制。

所以 Xcode 以 PatchTransaction 为核心：

```text
FileRead
  ↓
FileSnapshot
  ↓
CreatePatch
  ↓
DiffPreview
  ↓
PermissionPipeline
  ↓
ApplyPatch
  ↓
UpdateSnapshot
  ↓
PatchRecord
```

## Safe Editing Kernel 必须满足的不变量

1. 未读取不能修改。
2. 局部读取不能修改。
3. 文件 mtime/hash 变化不能修改。
4. old text 不存在不能修改。
5. old text 多处匹配不能默认修改。
6. 写入前必须生成 unified diff。
7. 写入后必须记录 PatchRecord。
8. 尽量支持 rollback。

## 当前实现

- Patch 文件保存到 `.xcode/patches/<patch_id>.json`。
- 审计记录追加写入 `.xcode/audit/patch_records.jsonl`。
- `ApplyPatch` 会拒绝 partial / metadata-only snapshot，错误码为 `patch.partial_snapshot_denied`。
- `ApplyPatch` 会在 `sha256` 或 `mtime_ns` 不匹配时拒绝写入，错误码为 `patch.conflict`。
- `RollbackPatch` 使用 patch 中保存的 `original_content` 恢复文件，并记录审计。
- 编辑事件通过 EventBus 发出，包括 `patch.create.started`、`patch.created`、`patch.apply.started`、`patch.applied`、`patch.rollback.started`、`patch.rolled_back` 和 `patch.audit.recorded`。

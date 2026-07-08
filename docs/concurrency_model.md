# Concurrency Model

Phase G adds conservative local locks for write-capable operations.

Lock types:

- `workspace.write.lock`
- `patch.apply.lock`
- `approval.decision.lock`

Commands:

```bash
xcode-agent lock status --root .
xcode-agent lock status --root . --json
xcode-agent lock release --root . --stale
```

A write-capable agent run must hold `workspace.write.lock`. `patch.apply` must
hold `patch.apply.lock`. Approval decision writes use `approval.decision.lock`.
read-only commands such as run report, run list, trace show, state doctor, and
lock status do not require the workspace write lock.

Locks do not replace Phase B patch conflict detection. They reduce concurrent
write risk before patch flow reaches hash and mtime checks.

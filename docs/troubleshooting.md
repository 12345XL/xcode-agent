# Troubleshooting

Start with product diagnostics:

```bash
xcode-agent doctor --root . --state --security --locks --usage --json
```

Common workflows:

- Corrupted trace or checkpoint: run `state doctor`, then `state repair` as a
  dry-run. Use `state repair --apply` only after reviewing the repair plan.
- Interrupted run: use `run status`, then `run resume` or `run abandon`.
- Stale patch during resume: review the patch again; resume will not apply it.
- Concurrent run blocked: inspect `lock status` and only release stale locks.
- State directory growth: check `state usage`, then dry-run cleanup before apply.

Debug bundles should be produced with `state export`. Exports redact secrets and
are intended for local support handoff.

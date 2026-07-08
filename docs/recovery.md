# Recovery

Phase G adds interrupted run status, abandon, and safe resume primitives.

Commands:

```bash
xcode-agent run list --root . --status interrupted
xcode-agent run status <run-id> --root .
xcode-agent run abandon <run-id> --root .
xcode-agent run resume <run-id> --root .
```

`run abandon` marks the run state and preserves trace, checkpoint, approval, and
patch audit history. `run resume` reloads the latest checkpoint, checks
pending approvals and pending patches, and rechecks the workspace snapshot
before starting a new recovery run. It does not automatically apply old patches.

If a pending patch is stale or conflicting, resume is blocked and reports
`recovery.stale_patch`.

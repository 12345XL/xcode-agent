# Cleanup And Retention

Phase G adds state usage and default dry-run cleanup for long-running local
workspaces.

Commands:

```bash
xcode-agent state usage --root .
xcode-agent trace --root . cleanup --older-than 30d
xcode-agent checkpoint --root . cleanup --older-than 30d
xcode-agent state cleanup --root . --older-than 30d
xcode-agent state cleanup --root . --older-than 30d --apply
```

The retention policy is local and explicit. Cleanup defaults to dry-run and does
not delete files unless `--apply` is set.
Cleanup only removes eligible files under `.xcode/`. It does not modify
workspace source files.

Protected items include active runs, interrupted runs unless explicitly
included, pending approval state, and patch audit history. Apply cleanup writes a
cleanup report under `.xcode/cleanup/` with secret redaction.

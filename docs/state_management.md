# State Management

Runtime state lives under `.xcode/`. Phase G adds state integrity checks,
default dry-run repair, and redacted state export.

Commands:

```bash
xcode-agent state doctor --root .
xcode-agent state doctor --root . --json
xcode-agent state repair --root .
xcode-agent state repair --root . --apply
xcode-agent state export --root . --output state.zip
```

`state doctor` detects corrupted checkpoint JSON, corrupted trace JSONL,
corrupted approval state, corrupted patch audit records, and malformed run
state. It reports `PASS`, `WARN`, or `FAIL` without crashing on bad state.

`state repair` defaults to dry-run. With `--apply`, repair writes a `.bak` backup
before rewriting or quarantining corrupted state files. Repair does not apply
patches, approve requests, deny requests, or edit workspace source files.

`state export` creates a redacted zip bundle for support and debugging.

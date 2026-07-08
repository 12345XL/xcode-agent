# Run Reports

Phase G adds run report and export support for local audit and troubleshooting.
Reports are generated from existing `.xcode/` state only. They do not call an
LLM, do not access the network, and do not modify workspace source files.

Commands:

```bash
xcode-agent run list --root .
xcode-agent run status <run-id> --root .
xcode-agent run report <run-id> --root .
xcode-agent run report <run-id> --root . --format json
xcode-agent run report <run-id> --root . --format markdown
xcode-agent run export <run-id> --root . --output report.md
```

Reports include run status, checkpoints, trace references, patch audit records,
approval decisions, changed files, errors, and redaction status. Secret values
such as API keys and authorization headers are redacted before output.

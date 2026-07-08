# Operational Playbook

Recommended Phase G local operations:

```bash
xcode-agent doctor --root . --state --security --locks --usage --json
xcode-agent run list --root .
xcode-agent state usage --root .
xcode-agent state cleanup --root . --older-than 30d
```

Before sharing state for debugging:

```bash
xcode-agent state export --root . --output state.zip
```

Before applying repairs or cleanup:

- Review the dry-run output.
- Confirm no active run needs the protected state.
- Confirm pending approvals and unapplied patch audit records are preserved.
- Keep `.bak` files from repair until the workspace is known good.

Phase G non-goals remain commercial SaaS, team accounts, billing, public API,
full UI, plugin marketplace, Multi-agent orchestration, and Sub-agent teammate
mechanisms. Phase H is the future candidate for Multi-agent and Sub-agent
runtime work.

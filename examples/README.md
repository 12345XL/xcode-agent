# Xcode Agent Examples

These examples are small, local-first demos for the Phase F open source MVP.
They are designed to be copied to a temporary directory before running so demo
state does not pollute the repository.

## Demos

- `broken_pytest_project`: shows a failing pytest case and a safe patch fix.
- `ruff_cleanup_project`: shows a lint cleanup workflow.
- `docs_update_project`: shows a documentation update workflow.
- `patch_approval_project`: shows patch review, approval, and apply.

Each demo includes:

- `README.md`: what the demo shows and the expected result.
- `run_demo.md`: reproducible CLI commands.
- `initial_state/`: files to copy into a temporary worktree.
- `expected_result/`: deterministic files used for patch creation.
- `eval.json`: an eval suite for the configured model profile.

Use a configured real model profile for demos. Reserve the `fake` profile for
explicit deterministic tests.

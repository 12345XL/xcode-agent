# Broken Pytest Project Demo

## What This Demo Shows

This demo shows how xcode-agent can inspect a small project, create a safe patch
for a failing pytest test, review the diff, approve it, and verify the result.

## Initial Problem

`calculator.add()` subtracts numbers instead of adding them, so
`tests/test_calculator.py` fails.

## How To Run

Follow `run_demo.md`. Copy this demo to a temporary directory first; do not run
the patch flow directly inside the repository copy.

## Expected Patch

The expected patch changes `calculator.py` from `return left - right` to
`return left + right`.

## How To Approve

Use `xcode-agent patch review <patch_id>` to create a pending approval, then run
`xcode-agent approval approve <approval_id> --apply`.

## How To Verify

Run `python -m pytest -q` in the temporary worktree. The test should pass after
the patch is approved and applied.

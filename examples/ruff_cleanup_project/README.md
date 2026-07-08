# Ruff Cleanup Project Demo

## What This Demo Shows

This demo shows a small lint cleanup workflow using the same patch review and
approval path as a real edit.

## Initial Problem

`script.py` has an unused import that ruff reports as `F401`.

## How To Run

Follow `run_demo.md` from a temporary copy of this demo.

## Expected Patch

The expected patch removes the unused import while preserving the program
behavior.

## How To Approve

Run `xcode-agent patch review <patch_id>`, inspect the diff, then approve with
`xcode-agent approval approve <approval_id> --apply`.

## How To Verify

Run `python -m ruff check .` in the temporary worktree. It should pass after the
patch is applied.

# Docs Update Project Demo

## What This Demo Shows

This demo shows a documentation-only patch that still goes through patch review
and approval.

## Initial Problem

The initial README has a placeholder and does not explain how to run the demo
application.

## How To Run

Follow `run_demo.md` from a temporary copy of this demo.

## Expected Patch

The expected patch replaces the placeholder README with a short usage section.

## How To Approve

Review the README diff with `xcode-agent patch review <patch_id>` and approve it
with `xcode-agent approval approve <approval_id> --apply`.

## How To Verify

Open the patched README and confirm it contains the `Usage` section.

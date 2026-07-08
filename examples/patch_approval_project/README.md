# Patch Approval Project Demo

## What This Demo Shows

This demo focuses on the Phase F approval CLI: review a patch, list the pending
approval, show details, approve it, and apply through `SessionRuntime`.

## Initial Problem

`app.py` reports `STATUS = "pending"`.

## How To Run

Follow `run_demo.md` from a temporary copy of this demo.

## Expected Patch

The expected patch changes the status to `approved`.

## How To Approve

Use `xcode-agent approval list`, `xcode-agent approval show <approval_id>`, and
`xcode-agent approval approve <approval_id> --apply`.

## How To Verify

Run `python app.py`. It should print `approved`.

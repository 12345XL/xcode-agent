# Release Checklist

Use this checklist before publishing an open source MVP release.

## Version And Changelog

- Update `pyproject.toml` version.
- Confirm `src/xcode_agent/__init__.py` exposes the same version.
- Update `CHANGELOG.md` with user-visible changes.

## Validation

- Run `python -m compileall -q src tests`.
- Run `python -m pytest -q`.
- Run `python -m ruff check .`.
- Confirm package metadata and import checks pass after `python -m pip install -e .[dev]`.

## CLI Smoke

- Run `xcode-agent --version`.
- Run `xcode-agent init <temp-workspace>`.
- Run `xcode-agent doctor --strict --root <temp-workspace>`.
- Run `xcode-agent config --root <temp-workspace> validate`.
- Run `xcode-agent model --root <temp-workspace> check fake`.
- Run `xcode-agent agent run "Inspect workspace and finish." --root <temp-workspace> --model fake`.
- Run a patch approval smoke:
  - `xcode-agent patch --root <temp-workspace> create <file> --content-file <expected-file>`
  - `xcode-agent patch --root <temp-workspace> review <patch_id>`
  - `xcode-agent approval --root <temp-workspace> approve <approval_id> --apply`

## Examples Smoke

- Run `python -m pytest -q tests/examples`.
- Confirm examples use a configured real model profile.
- Confirm examples do not require a real API key.
- Confirm examples are copied to temporary worktrees before execution.

## Documentation

- Confirm README quickstart matches the current CLI.
- Confirm `examples/README.md` lists all demo projects.
- Confirm `docs/security_model.md` exists before public release.
- Confirm known limitations are documented.

## Release

- Confirm CI is green on the release branch.
- Confirm no generated runtime state is committed.
- Create and push the release tag.
- Publish release notes from `CHANGELOG.md`.

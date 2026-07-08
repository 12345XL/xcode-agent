# Run Demo: Broken Pytest Project

From the repository root, copy the demo to a temporary worktree:

```powershell
$demo = Join-Path $env:TEMP "xcode-agent-demo-broken-pytest"
Remove-Item -LiteralPath $demo -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath examples\broken_pytest_project -Destination $demo -Recurse
Set-Location (Join-Path $demo "initial_state")
```

Run the agent with a configured real model profile:

```powershell
xcode-agent init .
xcode-agent agent run "Inspect the failing pytest demo." --plan --model default
```

Create and review the deterministic patch:

```powershell
$patch = xcode-agent patch --root . create calculator.py --content-file ..\expected_result\calculator.py | ConvertFrom-Json
$review = xcode-agent patch --root . review $patch.content.patch_id | ConvertFrom-Json
xcode-agent approval --root . show $review.content.approval.approval_id
xcode-agent approval --root . approve $review.content.approval.approval_id --apply
```

Verify:

```powershell
python -m pytest -q
```

Optional eval smoke, using a separate eval state directory:

```powershell
xcode-agent eval --root "$demo\eval_state" run "$demo\eval.json"
```

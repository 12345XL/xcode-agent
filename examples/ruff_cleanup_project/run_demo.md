# Run Demo: Ruff Cleanup Project

```powershell
$demo = Join-Path $env:TEMP "xcode-agent-demo-ruff-cleanup"
Remove-Item -LiteralPath $demo -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath examples\ruff_cleanup_project -Destination $demo -Recurse
Set-Location (Join-Path $demo "initial_state")
```

```powershell
xcode-agent init .
xcode-agent agent run "Inspect the ruff cleanup demo." --plan --model default
$patch = xcode-agent patch --root . create script.py --content-file ..\expected_result\script.py | ConvertFrom-Json
$review = xcode-agent patch --root . review $patch.content.patch_id | ConvertFrom-Json
xcode-agent approval --root . approve $review.content.approval.approval_id --apply
python -m ruff check .
```

Optional eval smoke:

```powershell
xcode-agent eval --root "$demo\eval_state" run "$demo\eval.json"
```

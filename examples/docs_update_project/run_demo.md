# Run Demo: Docs Update Project

```powershell
$demo = Join-Path $env:TEMP "xcode-agent-demo-docs-update"
Remove-Item -LiteralPath $demo -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath examples\docs_update_project -Destination $demo -Recurse
Set-Location (Join-Path $demo "initial_state")
```

```powershell
xcode-agent init .
xcode-agent agent run "Inspect the docs update demo." --plan --model default
$patch = xcode-agent patch --root . create README.md --content-file ..\expected_result\README.md | ConvertFrom-Json
$review = xcode-agent patch --root . review $patch.content.patch_id | ConvertFrom-Json
xcode-agent approval --root . approve $review.content.approval.approval_id --apply
Select-String -LiteralPath README.md -Pattern "Usage"
```

Optional eval smoke:

```powershell
xcode-agent eval --root "$demo\eval_state" run "$demo\eval.json"
```

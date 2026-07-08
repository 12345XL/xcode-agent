# Run Demo: Patch Approval Project

```powershell
$demo = Join-Path $env:TEMP "xcode-agent-demo-patch-approval"
Remove-Item -LiteralPath $demo -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath examples\patch_approval_project -Destination $demo -Recurse
Set-Location (Join-Path $demo "initial_state")
```

```powershell
xcode-agent init .
$patch = xcode-agent patch --root . create app.py --content-file ..\expected_result\app.py | ConvertFrom-Json
$review = xcode-agent patch --root . review $patch.content.patch_id | ConvertFrom-Json
xcode-agent approval --root . list
xcode-agent approval --root . show $review.content.approval.approval_id
xcode-agent approval --root . approve $review.content.approval.approval_id --apply
python app.py
```

Optional eval smoke:

```powershell
xcode-agent eval --root "$demo\eval_state" run "$demo\eval.json"
```

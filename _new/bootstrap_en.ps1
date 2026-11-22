# Run from PowerShell inside the cloned repo:  .\_new\bootstrap_en.ps1
# 1) keeps the old code on branch "legacy", 2) cleans main, 3) moves the new layout in, 4) commits.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (git status --porcelain --untracked-files=no) { throw "Tracked files have uncommitted changes. Commit or stash them first." }
if (git branch --list legacy) { throw "Branch 'legacy' already exists." }

git branch legacy
git rm -r -q .
Get-ChildItem _new -Force | Where-Object { $_.Name -notlike "bootstrap*.ps1" } | ForEach-Object { Move-Item $_.FullName . -Force }
git add -A
git commit -m "Start WheelXR from scratch (old overlay kept on branch legacy)"

Write-Host ""
Write-Host "Done. Delete the _new folder (only the scripts are left in it)."
Write-Host "Push: git push -u origin legacy ; git push origin HEAD"
Write-Host "Old ignored folders (dist/, __pycache__/) are still on disk; you can delete them."
Write-Host "Copy github-workflows/*.yml to .github/workflows/ and commit them."

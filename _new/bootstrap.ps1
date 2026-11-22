# Пускай от PowerShell в клонираното репо: .\_new\bootstrap.ps1
# 1) запазва стария код в клон `legacy`, 2) чисти main, 3) слага новата структура, 4) комитва.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (git status --porcelain --untracked-files=no) { throw "Има незакомитнати промени по следените файлове. Комитни или stash-ни първо." }
if (git branch --list legacy) { throw "Клонът legacy вече съществува." }

git branch legacy
git rm -r -q .
Get-ChildItem _new -Force | Where-Object { $_.Name -ne "bootstrap.ps1" } | ForEach-Object { Move-Item $_.FullName . -Force }
git add -A
git commit -m "Start WheelXR from scratch (old overlay kept on branch legacy)"

Write-Host "`nГотово. Изтрий папката _new (остана само този скрипт)."
Write-Host "Качване: git push -u origin legacy; git push origin HEAD"
Write-Host "Старите ignored папки (dist/, __pycache__/) са още на диска, можеш да ги изтриеш."

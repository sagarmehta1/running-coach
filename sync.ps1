# Garmin sync wrapper. Run this once interactively to log in and pull last 6 months.
# After first run, .env + tokens are saved and Claude can rerun this autonomously.

$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot

$exe = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\Scripts\garmin-givemydata.exe"

Write-Host ""
Write-Host "=== Garmin sync starting ===" -ForegroundColor Cyan
Write-Host "Pulling activities since 2024-08-15 (~21 months of history)."
Write-Host "If this is your first run:"
Write-Host "  1) Type your Garmin email + password when prompted."
Write-Host "  2) Answer Y to save credentials to .env."
Write-Host "  3) A Chrome window will open. Complete MFA / Cloudflare check there."
Write-Host "  4) Leave the terminal open until you see the sync finish."
Write-Host ""

& $exe --since 2024-08-15 --visible

Write-Host ""
Write-Host "=== Sync complete ===" -ForegroundColor Green
Write-Host "DB written to: $PSScriptRoot"

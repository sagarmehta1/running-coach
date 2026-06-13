# Non-interactive Garmin sync wrapper. Run by Task Scheduler.
# Uses the saved session in C:\Users\Sagar\.garmin-givemydata\garmin_session.json.
# Logs to sync.log with timestamps; keeps last ~500 lines.

$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot

$exe = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\Scripts\garmin-givemydata.exe"
$log = Join-Path $PSScriptRoot "sync.log"

$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $log -Value "`n=== $stamp sync starting (--days 7) ==="

try {
    & $exe --days 7 2>&1 | ForEach-Object { Add-Content -Path $log -Value $_ }
    $exit = $LASTEXITCODE
    $end = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $log -Value "=== $end sync finished (exit=$exit) ==="
} catch {
    Add-Content -Path $log -Value "=== ERROR: $_ ==="
}

# Rotate: keep last 500 lines of the log
if (Test-Path $log) {
    $lines = Get-Content $log -Tail 500
    Set-Content -Path $log -Value $lines
}

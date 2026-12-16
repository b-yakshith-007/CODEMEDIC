$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

Set-Location $repo

Write-Host "CodeMedic automatic Git sync started."

while ($true) {
    Start-Sleep -Seconds 10

    $status = git status --porcelain
    if (-not $status) {
        continue
    }

    git add -A
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    git commit -m "Auto update: $timestamp"
    if ($LASTEXITCODE -ne 0) {
        continue
    }

    git push origin main
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Pushed automatic update at $timestamp"
    }
}

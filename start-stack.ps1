$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker Compose unavailable. Use start.cmd for offline mode." }
$secret=Join-Path $PSScriptRoot ".db-password"
if (!(Test-Path $secret)) { [guid]::NewGuid().ToString("N") | Set-Content $secret -Encoding ascii }
$env:POSTGRES_PASSWORD=(Get-Content $secret -Raw).Trim()
docker compose up -d --wait
if ($LASTEXITCODE) { throw "Docker Compose failed" }
$env:REDIS_URL="redis://127.0.0.1:16379/0"
$env:DATABASE_URL="postgresql://postgres:$($env:POSTGRES_PASSWORD)@127.0.0.1:15432/postgres"
$url = "http://127.0.0.1:8000"
$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($listeners | Where-Object { $_.Port -eq 8000 -and $_.Address.ToString() -in @("127.0.0.1","0.0.0.0") }) {
    try {
        $health = Invoke-RestMethod -Uri "$url/health/storage" -TimeoutSec 5 -MaximumRedirection 0
    } catch {
        throw "Port 8000 is busy. Cannot verify OmniPilot at $url/health/storage. Check the listener before restarting."
    }
    if ($health.redis -eq "ok" -and $health.postgres -eq "ok" -and $health.pgvector) {
        Write-Host "OmniPilot is already running. Open $url/"
        return
    }
    throw "Port 8000 is busy and storage readiness could not be confirmed. Check $url/health/storage before restarting."
}
& .\start.cmd

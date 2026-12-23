$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker Compose unavailable. Use start.cmd for offline mode." }
$ErrorActionPreference='Continue'
docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
$ErrorActionPreference='Stop'
if ($LASTEXITCODE) {
    docker desktop start --timeout 90
    if ($LASTEXITCODE) { throw "Please start Docker Desktop first." }
}
$secret=Join-Path $PSScriptRoot ".db-password"
if (!(Test-Path $secret)) { [guid]::NewGuid().ToString("N") | Set-Content $secret -Encoding ascii }
$env:POSTGRES_PASSWORD=(Get-Content $secret -Raw).Trim()
docker compose up -d --wait
if ($LASTEXITCODE) { throw "Docker Compose failed" }
$env:REDIS_URL="redis://127.0.0.1:16379/0"
$env:DATABASE_URL="postgresql://postgres:$($env:POSTGRES_PASSWORD)@127.0.0.1:15432/postgres"
if (!(Test-Path .\.venv\Scripts\python.exe)) { python -m venv .venv }
& .\.venv\Scripts\python.exe -c "import celery,main,mcp"
if ($LASTEXITCODE) {
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
}
$port = if ($env:OMNI_PORT) { [int]$env:OMNI_PORT } else { 8020 }
$url = "http://127.0.0.1:$port"
if ([System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
    $config = Invoke-RestMethod -Uri "$url/jobs/config" -TimeoutSec 4 -MaximumRedirection 0
    if ($config.enabled) { Write-Host "OmniPilot queue already running at $url"; return }
    throw "Port occupied. Set OMNI_PORT to another local port."
}
Write-Host "Starting OmniPilot at $url"
& .\.venv\Scripts\python.exe -m workers.launch

[CmdletBinding()]
param(
    [int]$Port = 8000,
    [ValidateRange(1,10)][int]$Fps = 5,
    [ValidateRange(0.4,0.95)][double]$Quality = 0.8,
    [string]$ComPort,
    [switch]$SkipBuild,
    [switch]$SkipInference,
    [switch]$SkipFoodInference,
    [ValidateSet('historical','studio')][string]$DeviceMode = 'historical'
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$health = "http://127.0.0.1:$Port/api/v1/health"

if (-not (Test-Path -LiteralPath $python)) { throw "Missing virtual environment: $python" }
if (-not $SkipBuild) {
    & npm.cmd --prefix (Join-Path $root 'visualisation') run build
    if ($LASTEXITCODE) { throw 'Visualisation build failed.' }
}

if (-not $SkipFoodInference) {
    $foodPython = Join-Path $root '.venv-food\Scripts\python.exe'
    $foodCheckpoint = Join-Path $root 'models\nutriconsistnet\reference\nutriconsistnet_v2.pt'
    if (-not (Test-Path -LiteralPath $foodPython) -or -not (Test-Path -LiteralPath $foodCheckpoint)) {
        Write-Warning 'Food inference environment/checkpoint missing; photo feeding will be unavailable.'
    } else {
        $foodReady = $false
        try { $foodReady = (Invoke-RestMethod -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 2).status -eq 'ok' } catch {}
        if (-not $foodReady) {
            Start-Process -FilePath $foodPython -ArgumentList @('-m','uvicorn','food_model.service:app','--host','127.0.0.1','--port','8001') -WorkingDirectory $root -WindowStyle Hidden
            $foodDeadline = (Get-Date).AddSeconds(90)
            do { Start-Sleep -Milliseconds 500; try { $foodReady = (Invoke-RestMethod -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 2).status -eq 'ok' } catch {} } until ($foodReady -or (Get-Date) -gt $foodDeadline)
        }
        if (-not $foodReady) { Write-Warning 'NutriConsistNet service did not become ready; inspect the food service manually.' }
    }
}

$running = $false
try {
    $healthResponse = Invoke-RestMethod -Uri $health -TimeoutSec 1
    if ($healthResponse.status -eq 'ok' -and $healthResponse.service -ne 'little-me') {
        throw "Port $Port is occupied by an outdated backend. Stop it before starting Little Me."
    }
    $running = $healthResponse.status -eq 'ok' -and $healthResponse.service -eq 'little-me'
} catch {
    if ($_.Exception.Message -like '*outdated backend*') { throw }
}
if (-not $running) {
    $backendArgs = @('-m','uvicorn','state_engine.api:app','--host','0.0.0.0','--port',"$Port")
    Start-Process -FilePath $python -ArgumentList $backendArgs -WorkingDirectory $root -WindowStyle Hidden
    $deadline = (Get-Date).AddSeconds(30)
    do {
        Start-Sleep -Milliseconds 300
        try { $running = (Invoke-RestMethod -Uri $health -TimeoutSec 1).status -eq 'ok' } catch {}
    } until ($running -or (Get-Date) -gt $deadline)
    if (-not $running) { throw "Backend did not become healthy at $health" }
}

$route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Sort-Object RouteMetric | Select-Object -First 1
$lanIp = if ($route) {
    Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '169.254.*' } | Select-Object -ExpandProperty IPAddress -First 1
} else { $null }
if (-not $lanIp) { throw 'Could not determine the PC LAN IPv4 address.' }
try { $lanReady = (Invoke-RestMethod -Uri "http://${lanIp}:$Port/api/v1/health" -TimeoutSec 2).status -eq 'ok' } catch { $lanReady = $false }
if (-not $lanReady) { throw "Port $Port is healthy only on localhost or blocked by Windows Firewall. Stop the old localhost-only service, allow Python on Private networks, then run this script again." }

if (-not $SkipInference) {
    $inferenceArgs = @('-m','sensors.acoustic_inference','--api-base',"http://127.0.0.1:$Port")
    if ($ComPort) { $inferenceArgs += @('--port',$ComPort) }
    Start-Process -FilePath $python -ArgumentList $inferenceArgs -WorkingDirectory $root -WindowStyle Hidden
}

$deviceUrl = "http://127.0.0.1:$Port/device?fps=$Fps&quality=$Quality"
$espUrl = "http://${lanIp}:$Port/api/v1/frame/latest"
if ($DeviceMode -eq 'historical') {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$Port/api/v1/device/source" -ContentType 'application/json' -Body '{"mode":"historical","replay_index":-1}' | Out-Null
}
Write-Host "Backend healthy: $health" -ForegroundColor Green
Write-Host "PC LAN IP:       $lanIp"
Write-Host "ESP32 frame URL: $espUrl" -ForegroundColor Cyan
Write-Host "Set DEVICE_SERVER_BASE_URL to http://${lanIp}:$Port before flashing."
Write-Host "Device source:      $DeviceMode"
Write-Host 'Keep this browser tab open. Background/minimized/locked-browser FPS depends on browser throttling.'
Start-Process $deviceUrl

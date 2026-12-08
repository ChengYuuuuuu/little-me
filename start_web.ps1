[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$ComPort,
    [switch]$SkipInference,
    [switch]$SkipFoodInference
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$children = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()

function Wait-Health([string]$Uri,[int]$Seconds=30) {
    $deadline=(Get-Date).AddSeconds($Seconds)
    do { Start-Sleep -Milliseconds 300; try { return Invoke-RestMethod -Uri $Uri -TimeoutSec 2 } catch {} } while((Get-Date)-lt $deadline)
    throw "Service did not become healthy: $Uri"
}
function Start-Child([string]$File,[string[]]$Arguments) {
    $process=Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $root -WindowStyle Hidden -PassThru
    $children.Add($process); return $process
}

try {
    $health=$null
    try {$health=Invoke-RestMethod "http://127.0.0.1:$Port/api/v1/health" -TimeoutSec 2} catch {}
    if($health -and $health.service -ne 'little-me'){throw "Port $Port is occupied by a non-Little-Me service."}
    if(-not $health){
        Start-Child $python @('-m','uvicorn','state_engine.api:app','--host','127.0.0.1','--port',"$Port") | Out-Null
        $health=Wait-Health "http://127.0.0.1:$Port/api/v1/health"
    }
    if($health.service -ne 'little-me'){throw 'Little Me backend identity check failed.'}

    if(-not $SkipFoodInference){
        $foodPython=Join-Path $root '.venv-food\Scripts\python.exe'
        try {$food=Invoke-RestMethod 'http://127.0.0.1:8001/health' -TimeoutSec 2} catch {$food=$null}
        if(-not $food){
            if(-not(Test-Path $foodPython)){throw 'Food inference environment is missing.'}
            Start-Child $foodPython @('-m','uvicorn','food_model.service:app','--host','127.0.0.1','--port','8001') | Out-Null
            Wait-Health 'http://127.0.0.1:8001/health' 90 | Out-Null
        }
    }
    if(-not $SkipInference){
        $acousticArgs=@('-m','sensors.acoustic_inference','--api-base',"http://127.0.0.1:$Port")
        if($ComPort){$acousticArgs+=@('--port',$ComPort)}
        $acoustic=Start-Child $python $acousticArgs
        Start-Sleep -Seconds 1
        if($acoustic.HasExited){throw 'Acoustic inference exited; close Serial Monitor and check COM port.'}
    }
    Write-Host "Little Me web: http://127.0.0.1:$Port/" -ForegroundColor Green
    Write-Host 'Web-only mode: no /device page, JPEG publisher, Chromium automation, or ESP32 display service.'
    Write-Host 'Press Ctrl+C to stop services started by this script.'
    Start-Process "http://127.0.0.1:$Port/"
    while($true){Start-Sleep -Seconds 1}
} finally {
    foreach($child in $children){if($child -and -not $child.HasExited){Stop-Process -Id $child.Id -ErrorAction SilentlyContinue}}
}

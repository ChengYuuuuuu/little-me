[CmdletBinding()]
param([int]$Port=8000,[switch]$SkipBuild)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$python=Join-Path $root '.venv\Scripts\python.exe'
if(-not(Test-Path -LiteralPath $python)){throw "Missing virtual environment: $python"}
if(-not $SkipBuild){& npm.cmd --prefix (Join-Path $root 'visualisation') run build;if($LASTEXITCODE){exit $LASTEXITCODE}}
Write-Host "Development Mode: http://127.0.0.1:$Port/"
Write-Host "Device Mode:      http://127.0.0.1:$Port/device"
Write-Host "Landscape Studio: http://127.0.0.1:$Port/studio"
Write-Host "Legacy tree:      http://127.0.0.1:$Port/legacy-tree"
Write-Host "State API:        http://127.0.0.1:$Port/api/v1/health"
Write-Host "Latest frame:     http://127.0.0.1:$Port/api/v1/frame/latest"
Write-Host 'Press Ctrl+C to stop. The API runs in this process and leaves no background child.'
Set-Location -LiteralPath $root
& $python -m uvicorn state_engine.api:app --host 127.0.0.1 --port $Port

[CmdletBinding()]
param(
    [string]$Port,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python)) {
    throw "Python environment not found: $python. Create .venv and install requirements.txt first."
}

Set-Location -LiteralPath $projectRoot
$arguments = @('-m', 'sensors.serial_receiver')
if ($Port) { $arguments += @('--port', $Port) }
if ($Quiet) { $arguments += '--quiet' }

Write-Host 'Starting Digital Bonsai audio collection (Ctrl+C to stop).'
Write-Host "Database: $(Join-Path $projectRoot 'data\bonsai.db')"
& $python @arguments
exit $LASTEXITCODE

param(
    [switch]$LoginCheck
)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot
$arguments = @("-m", "health")
if ($LoginCheck) {
    $arguments += "--login-check"
}
& (Join-Path $projectRoot ".venv\Scripts\python.exe") @arguments
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

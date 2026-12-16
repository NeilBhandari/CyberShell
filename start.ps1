param(
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')]
    [string]$DockerWsl,
    [ValidateRange(1,65535)]
    [int]$Port = 8717,
    [switch]$Open,
    [switch]$SetupOnly,
    [switch]$Check,
    [switch]$Refresh
)
$ErrorActionPreference = "Stop"
$previousDistro = $env:CYBERSHELL_DOCKER_WSL
try {
    if ($DockerWsl) { $env:CYBERSHELL_DOCKER_WSL = $DockerWsl }
    $options = @((Join-Path $PSScriptRoot "start.py"), "--port", $Port)
    if ($Open) { $options += "--open" }
    if ($SetupOnly) { $options += "--setup-only" }
    if ($Check) { $options += "--check" }
    if ($Refresh) { $options += "--refresh" }
    python @options
    exit $LASTEXITCODE
} finally {
    $env:CYBERSHELL_DOCKER_WSL = $previousDistro
}

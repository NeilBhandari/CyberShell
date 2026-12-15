$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path .venv/Scripts/python.exe)) {
    python -m venv .venv
    if ($LASTEXITCODE) { throw "Python environment setup failed." }
}
$python = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw "Dependency installation failed." }
npm.cmd --prefix web ci --no-audit --no-fund
if ($LASTEXITCODE) { throw "Web dependency installation failed." }
npm.cmd --prefix web run build
if ($LASTEXITCODE) { throw "Frontend build failed." }
Write-Host "CyberShell   http://127.0.0.1:8717"
& $python -m cybershell

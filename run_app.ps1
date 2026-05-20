$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (!(Test-Path $VenvPython)) {
    throw "Project virtual environment not found. Run .\setup_venv.ps1 first."
}

Set-Location $ProjectRoot
& $VenvPython (Join-Path $ProjectRoot "main.py")

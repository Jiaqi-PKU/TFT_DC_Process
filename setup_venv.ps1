$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$BundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

function Resolve-BasePython {
    if (Test-Path $BundledPython) {
        return $BundledPython
    }

    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        return "py"
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        return $python.Source
    }

    throw "No usable Python was found. Install Python 3.11+ or run this project from Codex with the bundled runtime."
}

$BasePython = Resolve-BasePython

if (!(Test-Path $VenvPython)) {
    Write-Host "Creating project virtual environment at $VenvDir"
    if ($BasePython -eq "py") {
        & py -3 -m venv $VenvDir
    } else {
        & $BasePython -m venv $VenvDir
    }
}

Write-Host "Installing project dependencies into .venv"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $ProjectRoot "requirements.txt")

Write-Host ""
Write-Host "Done. Run the app with:"
Write-Host "  .\run_app.ps1"

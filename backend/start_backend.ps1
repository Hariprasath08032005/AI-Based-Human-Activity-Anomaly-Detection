$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment not found at $PythonExe. Run 'python -m venv .venv' and install backend\requirements.txt first."
}

$env:PYTHONPATH = $ProjectRoot
Write-Host "Starting SentinelAI FastAPI backend at http://127.0.0.1:8000 ..." -ForegroundColor Cyan
& $PythonExe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

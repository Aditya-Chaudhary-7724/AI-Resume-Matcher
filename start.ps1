# Start backend and frontend together on Windows (PowerShell) for local development.
# Usage: .\start.ps1                     (backend on 8000)
#        .\start.ps1 -BackendPort 8010   (if port 8000 is already in use)
#
# The backend runs with --reload, so code changes are picked up without a
# restart. A server left over from an earlier .\start.ps1 is stopped first;
# any other program on the ports is reported instead of being used by mistake.
param([int]$BackendPort = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$frontendPort = 5173

if (-not (Test-Path $python)) {
    Write-Error 'Backend virtualenv missing. Run the installation steps in README.md first.'
}
if (-not (Test-Path (Join-Path $root 'frontend\node_modules'))) {
    Write-Error "Frontend dependencies missing. Run 'npm install' in frontend\ first."
}

function Get-PortOwners([int]$Port) {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
}

# Free a port if it is held by this project's own server (pattern), else stop.
function Clear-Port([int]$Port, [string]$Pattern, [string]$Name, [string]$Hint) {
    $owners = @(Get-PortOwners $Port)
    if ($owners.Count -eq 0) { return }
    foreach ($procId in $owners) {
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue).CommandLine
        if ($cmd -and $cmd.Contains($Pattern)) {
            Write-Host "Stopping an earlier $Name on port $Port (PID $procId)."
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
    }
    for ($i = 0; $i -lt 20; $i++) {
        if (@(Get-PortOwners $Port).Count -eq 0) { return }
        Start-Sleep -Milliseconds 250
    }
    Write-Host "Port $Port is already in use by another program:" -ForegroundColor Red
    foreach ($procId in @(Get-PortOwners $Port)) {
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue).CommandLine
        Write-Host "  PID ${procId}: $cmd" -ForegroundColor Red
    }
    Write-Host $Hint -ForegroundColor Red
    exit 1
}

Clear-Port $BackendPort 'uvicorn app.main:app' 'backend' 'Stop it, or choose another port: .\start.ps1 -BackendPort 8010'
Clear-Port $frontendPort (Join-Path $root 'frontend\node_modules') 'frontend' 'Stop it, then run .\start.ps1 again.'

$backend = Start-Process -FilePath $python -WorkingDirectory (Join-Path $root 'backend') `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', $BackendPort, '--reload', '--reload-dir', 'app' `
    -PassThru -NoNewWindow
try {
    Write-Host "Backend:  http://127.0.0.1:$BackendPort  (API docs: http://127.0.0.1:$BackendPort/docs)"
    Write-Host "Frontend: http://127.0.0.1:$frontendPort"
    $env:BACKEND_URL = "http://127.0.0.1:$BackendPort"
    Push-Location (Join-Path $root 'frontend')
    npx vite --host 127.0.0.1 --port $frontendPort --strictPort
}
finally {
    Pop-Location
    # Ctrl+C lands here too. With --reload, uvicorn runs a worker as a child
    # of the reloader, so stop the whole process tree.
    if (-not $backend.HasExited) {
        & taskkill.exe /PID $backend.Id /T /F 2>&1 | Out-Null
    }
}

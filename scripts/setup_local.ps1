$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Require-Command($Name, $Fix) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Missing prerequisite: $Name. $Fix"
    }
}

Require-Command "docker" "Install Docker Desktop, start it, and rerun this script."
$Poetry = "poetry"
if (-not (Get-Command $Poetry -ErrorAction SilentlyContinue)) {
    $LocalPoetry = Join-Path $ProjectRoot ".venv\Scripts\poetry.exe"
    if (Test-Path $LocalPoetry) {
        $Poetry = $LocalPoetry
    } else {
        throw "Missing prerequisite: poetry. Install Poetry from https://python-poetry.org/docs/#installation and rerun this script."
    }
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker is installed but not running. Start Docker Desktop, then rerun this script."
}

docker compose version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose v2 is required. Update Docker Desktop or install the Compose plugin."
}

Write-Host "Installing Python dependencies..."
& $Poetry install

& $Poetry run python scripts/setup_local.py @args

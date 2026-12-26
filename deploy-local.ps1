# Run from any directory. Use -SkipPull for the current checkout before merging into dev.
[CmdletBinding()]
param(
    [switch]$SkipPull,
    [switch]$SkipFrontend,
    [switch]$NoCache
)

$ErrorActionPreference = 'Stop'

# Windows PowerShell 5.1 does not throw on non-zero native exit codes.
function Invoke-PraxisCommand($Program) {
    & $Program @args
    if ($LASTEXITCODE -ne 0) {
        throw "$Program $($args -join ' ') failed (exit code $LASTEXITCODE)."
    }
}

function Update-PraxisDev {
    if (Invoke-PraxisCommand git status --porcelain) {
        throw 'Save your changes before switching branches, or use -SkipPull to run this checkout.'
    }

    Invoke-PraxisCommand git fetch origin refs/heads/dev:refs/remotes/origin/dev
    git cat-file -e 'origin/dev:compose.local.yaml'
    if ($LASTEXITCODE -ne 0) {
        throw 'The local stack has not reached origin/dev yet. Run .\deploy-local.ps1 -SkipPull on the feature branch.'
    }

    git show-ref --verify --quiet refs/heads/dev
    if ($LASTEXITCODE -eq 0) {
        git merge-base --is-ancestor dev origin/dev
        if ($LASTEXITCODE -ne 0) {
            throw 'Local dev contains commits outside origin/dev. Reconcile them first or use -SkipPull.'
        }
        Invoke-PraxisCommand git switch dev
        Invoke-PraxisCommand git merge --ff-only origin/dev
    } else {
        Invoke-PraxisCommand git switch --track -c dev origin/dev
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $SkipPull) {
        Write-Host 'Updating dev from origin...'
        Update-PraxisDev
        # Use the launcher from the updated checkout, including any changes to this file.
        & "$PSScriptRoot\deploy-local.ps1" -SkipPull -SkipFrontend:$SkipFrontend -NoCache:$NoCache
        return
    }

    if (-not (Test-Path -LiteralPath .env -PathType Leaf)) {
        throw 'Missing .env. Copy .env.example to .env and configure the required keys in docs/LOCAL_SETUP.md.'
    }

    docker info --format '{{.ServerVersion}}' | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Starting Docker Desktop...'
        Invoke-PraxisCommand docker desktop start
    }

    $compose = @('compose', '-f', 'compose.local.yaml')
    $services = @('backend')
    if (-not $SkipFrontend) { $services += 'frontend' }

    Invoke-PraxisCommand docker @compose config --quiet
    $build = @('build')
    if ($NoCache) { $build += '--no-cache' }
    Invoke-PraxisCommand docker @compose @build @services
    Invoke-PraxisCommand docker @compose up --detach --wait --wait-timeout 300 @services

    if (-not $SkipFrontend) { Write-Host 'Praxis      http://localhost:5173' }
    Write-Host 'API docs    http://localhost:8000/docs'
    Write-Host 'Health      http://localhost:8000/health'
    Write-Host 'Qdrant      http://localhost:6333/dashboard'
    Write-Host 'To stop, run docker compose -f compose.local.yaml down'
} finally {
    Pop-Location
}

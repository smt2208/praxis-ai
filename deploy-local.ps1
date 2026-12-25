<#
.SYNOPSIS
    Pulls the latest code from the `dev` branch and deploys Praxis AI locally using Docker Desktop + Vite.

.DESCRIPTION
    1. Pulls latest changes from `origin/dev`
    2. Ensures Docker network `praxis-net`, PostgreSQL (`praxis-postgres`), and Qdrant (`praxis-qdrant`) are running
    3. Builds and starts the FastAPI backend container (`praxis-api-local`) on http://localhost:8000
    4. Verifies http://localhost:8000/health
    5. Installs frontend dependencies and starts the Vite dev server on http://localhost:5173

.EXAMPLE
    .\deploy-local.ps1
    .\deploy-local.ps1 -SkipPull
    .\deploy-local.ps1 -SkipFrontend
#>
[CmdletBinding()]
param(
    [switch]$SkipPull,
    [switch]$SkipFrontend,
    [switch]$NoCache
)

$ErrorActionPreference = "Continue"
$RepoRoot = $PSScriptRoot
Set-Location $RepoRoot

$Branch = "dev"
$NetworkName = "praxis-net"
$PostgresContainer = "praxis-postgres"
$QdrantContainer = "praxis-qdrant"
$ApiContainer = "praxis-api-local"
$ApiImage = "praxis-backend:dev"
# Both local containers must use the credentials of the existing local PostgreSQL volume.
$LocalDatabase = @("-e", "POSTGRES_USER=postgres", "-e", "POSTGRES_PASSWORD=postgres", "-e", "POSTGRES_DB=praxis")

function Write-Step($Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

# 1. Verify Docker Desktop is running
Write-Step "Checking Docker Desktop..."
docker info --format "{{.ServerVersion}}" *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running. Start Docker Desktop and re-run this script."
}

# 2. Pull latest code from `dev`
if (-not $SkipPull) {
    Write-Step "Pulling latest code from origin/$Branch..."
    $dirty = git status --porcelain
    if ($dirty) {
        throw "Working tree has uncommitted changes. Commit or stash them before deploying from '$Branch', or run with -SkipPull."
    }

    git fetch origin $Branch
    if ($LASTEXITCODE -ne 0) { throw "git fetch origin $Branch failed." }

    $currentBranch = (git rev-parse --abbrev-ref HEAD).Trim()
    if ($currentBranch -ne $Branch) {
        git checkout $Branch
        if ($LASTEXITCODE -ne 0) { throw "Failed to switch to branch '$Branch'." }
    }

    git pull --ff-only origin $Branch
    if ($LASTEXITCODE -ne 0) { throw "git pull --ff-only origin $Branch failed." }
} else {
    Write-Step "Skipping git pull (-SkipPull enabled)."
}

# 3. Ensure .env exists
if (-not (Test-Path (Join-Path $RepoRoot ".env"))) {
    throw ".env file not found in $RepoRoot. Copy .env.example to .env and fill in OPENAI_API_KEY and required settings."
}

# 4. Ensure shared Docker network exists
Write-Step "Ensuring Docker network '$NetworkName'..."
docker network inspect $NetworkName *> $null
if ($LASTEXITCODE -ne 0) {
    docker network create $NetworkName | Out-Null
}

# 5. Ensure PostgreSQL container is running on the shared network
Write-Step "Ensuring PostgreSQL ($PostgresContainer)..."
$pgExists = docker ps -a --format "{{.Names}}" | Where-Object { $_ -eq $PostgresContainer }
if (-not $pgExists) {
    docker run -d `
        --name $PostgresContainer `
        --network $NetworkName `
        --restart unless-stopped `
        @LocalDatabase `
        -p 127.0.0.1:5432:5432 `
        -v praxis_pgdata:/var/lib/postgresql/data `
        postgres:16-alpine | Out-Null
} else {
    docker start $PostgresContainer *> $null
    docker network connect $NetworkName $PostgresContainer *> $null
}

# Wait for Postgres readiness
Write-Host "Waiting for PostgreSQL to accept connections..."
for ($i = 0; $i -lt 30; $i++) {
    docker exec $PostgresContainer pg_isready -U postgres -d praxis *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 1
}
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL did not become ready in time."
}

# 6. Ensure Qdrant container is running on the shared network
Write-Step "Ensuring Qdrant ($QdrantContainer)..."
$qdExists = docker ps -a --format "{{.Names}}" | Where-Object { $_ -eq $QdrantContainer }
if (-not $qdExists) {
    docker run -d `
        --name $QdrantContainer `
        --network $NetworkName `
        --restart unless-stopped `
        -p 127.0.0.1:6333:6333 `
        -p 127.0.0.1:6334:6334 `
        -v praxis_qdrant:/qdrant/storage `
        qdrant/qdrant:latest | Out-Null
} else {
    docker start $QdrantContainer *> $null
    docker network connect $NetworkName $QdrantContainer *> $null
}

# 7. Build and restart the FastAPI backend container
Write-Step "Building backend Docker image ($ApiImage)..."
$buildArgs = @("build", "-t", $ApiImage)
if ($NoCache) { $buildArgs += "--no-cache" }
$buildArgs += "./backend"
docker @buildArgs
if ($LASTEXITCODE -ne 0) { throw "Docker build failed." }

Write-Step "Restarting backend container ($ApiContainer)..."
docker rm -f $ApiContainer *> $null

docker run -d `
    --name $ApiContainer `
    --network $NetworkName `
    --restart unless-stopped `
    -p 127.0.0.1:8000:8000 `
    --env-file (Join-Path $RepoRoot ".env") `
    @LocalDatabase `
    -e POSTGRES_HOST=$PostgresContainer `
    -e POSTGRES_PORT=5432 `
    -e QDRANT_URL="http://${QdrantContainer}:6333" `
    -e QDRANT_API_KEY="" `
    -e APP_URL="http://localhost:5173" `
    $ApiImage | Out-Null

if ($LASTEXITCODE -ne 0) { throw "Failed to start $ApiContainer." }

# Wait for backend /health
Write-Host "Waiting for backend health check at http://localhost:8000/health..."
$healthy = $false
for ($i = 0; $i -lt 45; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 2 -ErrorAction Stop
        if ($resp.postgres -and $resp.qdrant) {
            $healthy = $true
            break
        }
    } catch {
        # Still starting up / warming models
    }
    Start-Sleep -Seconds 2
}

if (-not $healthy) {
    Write-Host "`nBackend did not report healthy in time. Recent logs:" -ForegroundColor Yellow
    docker logs --tail 50 $ApiContainer
    throw "Backend health check failed."
}

Write-Host "Backend is healthy!" -ForegroundColor Green

# 8. Frontend install & launch
if (-not $SkipFrontend) {
    Write-Step "Preparing frontend (http://localhost:5173)..."
    $frontendDir = Join-Path $RepoRoot "frontend"
    Push-Location $frontendDir
    try {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
    } finally {
        Pop-Location
    }

    # Only restart this checkout's Vite process. Never terminate another service on the port.
    $existingVite = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
    if ($existingVite) {
        foreach ($processId in ($existingVite.OwningProcess | Select-Object -Unique)) {
            $process = Get-CimInstance Win32_Process -Filter "ProcessId=$processId"
            if ($process.Name -ne "node.exe" -or $process.CommandLine -notlike "*$frontendDir*node_modules*vite*") {
                throw "Port 5173 is already in use by another process."
            }
            Stop-Process -Id $processId -ErrorAction Stop
        }
        Start-Sleep -Milliseconds 500
    }

    Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--port", "5173", "--strictPort" -WorkingDirectory $frontendDir -WindowStyle Hidden
}

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " Local deployment from '$Branch' complete!" -ForegroundColor Green
Write-Host "   Frontend : http://localhost:5173"
Write-Host "   Backend  : http://localhost:8000"
Write-Host "   Swagger  : http://localhost:8000/docs"
Write-Host "   Qdrant   : http://localhost:6333/dashboard"
Write-Host "   Logs     : docker logs -f $ApiContainer"
Write-Host "   Stop all : docker stop $ApiContainer $PostgresContainer $QdrantContainer"
Write-Host "============================================================`n" -ForegroundColor Green

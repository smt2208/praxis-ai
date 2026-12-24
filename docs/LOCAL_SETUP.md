# Praxis AI — Local Development Setup Guide (Windows + Docker Desktop)

Step-by-step instructions to run **Praxis AI** locally using **Docker Desktop** (PostgreSQL + Qdrant), **FastAPI**, and **React (Vite)**.

---

## Prerequisites

- **Docker Desktop** (running)
- **Python 3.11 – 3.13** (recommended: 3.11 or 3.12; avoid 3.14 until prebuilt wheels exist for `asyncpg`, `fastembed`, and `pymupdf`)
- **Node.js 18+** & `npm`
- **OpenAI API Key** (required)

---

## Step 1: Start PostgreSQL & Qdrant in Docker Desktop

Run the following in PowerShell:

```powershell
# 1. Start PostgreSQL 16 (with persistent volume)
docker run -d `
  --name praxis-postgres `
  -e POSTGRES_USER=postgres `
  -e POSTGRES_PASSWORD=postgres `
  -e POSTGRES_DB=praxis `
  -p 5432:5432 `
  -v praxis_pgdata:/var/lib/postgresql/data `
  postgres:16-alpine

# 2. Start Qdrant (REST API on 6333, Dashboard at http://localhost:6333/dashboard)
docker run -d `
  --name praxis-qdrant `
  -p 6333:6333 `
  -p 6334:6334 `
  -v praxis_qdrant:/qdrant/storage `
  qdrant/qdrant:latest
```

Verify both containers are running:

```powershell
docker ps --filter "name=praxis-"
```

> **Note:** You do not need to create tables or Qdrant collections manually. FastAPI automatically runs idempotent SQL migrations (`app/db/migrations/schema.py`) on startup, and Qdrant/Mem0 create collections on first use.

---

## Step 2: Configure `.env`

Create or update `.env` in the project root (based on `.env.example`):

```env
# ── Server & Runtime ──────────────────────────────────────────────────────────
API_HOST=0.0.0.0
API_PORT=8000
API_RELOAD=true
APP_BASE_URL=http://localhost:5173
CORS_ORIGINS=http://localhost:5173

# ── Authentication & Security (JWT) ───────────────────────────────────────────
SECRET_KEY=local-dev-secret-key-change-this-to-a-long-random-string
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

# ── PostgreSQL (Step 1 Docker Container) ──────────────────────────────────────
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=praxis

# ── Qdrant (Step 1 Docker Container — leave API key empty locally) ────────────
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
QDRANT_COLLECTION_NAME=praxis_documents

# ── AI Providers (OPENAI_API_KEY is required) ─────────────────────────────────
OPENAI_API_KEY=sk-proj-your-openai-api-key
DEFAULT_MODEL=gpt-5.4-mini-2026-03-17
FAST_MODEL=gpt-5.4-nano
EMBEDDING_MODEL=text-embedding-3-small
SPARSE_MODEL=Qdrant/bm25
MEM0_COLLECTION_NAME=praxis_memories

# ── Web Search (Optional — set at least one for web_search) ───────────────────
TAVILY_API_KEY=
FIRECRAWL_API_KEY=
EXA_API_KEY=

# ── Optional Services (graceful fallback when empty) ──────────────────────────
LLAMA_CLOUD_API_KEY=
RESEND_API_KEY=
AWS_S3_BUCKET=
LANGCHAIN_TRACING_V2=false
```

---

## Step 3: Set Up Python & Start the Backend

```powershell
cd e:\Personal_Running-projects\praxis-ai

# Create a fresh virtual environment with Python 3.12 (or 3.11 / 3.13)
Remove-Item -Recurse -Force .venv -ErrorAction SilentlyContinue
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv

# Activate and install dependencies
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt

# Start the FastAPI server
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify the backend is healthy:
- **Health check:** `http://localhost:8000/health` → `{"status":"healthy","database":"ok","qdrant":"ok"}`
- **Swagger UI:** `http://localhost:8000/docs`
- **Qdrant Dashboard:** `http://localhost:6333/dashboard`

---

## Step 4: Start the React Frontend

In a **second PowerShell terminal**:

```powershell
cd e:\Personal_Running-projects\praxis-ai\frontend
npm install
npm run dev
```

Open `http://localhost:5173`. In dev mode, `frontend/src/services/http.js` automatically targets `http://localhost:8000` (no frontend `.env` is required).

---

## Step 5: Verify a Local Test Account (Without Resend)

Login requires `is_verified = TRUE`. If `RESEND_API_KEY` is left empty locally, register a user in the UI and then mark it verified directly in PostgreSQL:

```powershell
docker exec -it praxis-postgres psql -U postgres -d praxis -c "UPDATE users SET is_verified = TRUE, verification_token = NULL WHERE email = 'your@email.com';"
```

---

## Everyday Start / Stop Commands

```powershell
# Stop Docker containers when finished
docker stop praxis-postgres praxis-qdrant

# Start them again next session (volumes preserve all data)
docker start praxis-postgres praxis-qdrant
```

### Reset Local Data (Fresh Slate)

```powershell
docker rm -f praxis-postgres praxis-qdrant
docker volume rm praxis_pgdata praxis_qdrant
```

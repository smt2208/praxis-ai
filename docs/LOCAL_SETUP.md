# Local Praxis workspace

Use Git, PowerShell and Docker Desktop with Linux containers and Compose v2.20 or newer. The images include Python 3.11 and Node 22. Host Python and Node installations are optional.

## First setup

Use a local `.env` in the repository root. Only copy the example if the file is missing.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

- Set `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` before the first database start. Pick a strong local password. The PostgreSQL volume retains these initial credentials across restarts.
- Set a unique `SECRET_KEY` and a working `OPENAI_API_KEY`. Registration requires a verification email, so configure `RESEND_API_KEY` and a verified sender for new accounts.
- Leave unused optional provider keys blank. OpenAI, email, search, cloud parsing and S3 use real services when configured. Local PostgreSQL and Qdrant store separate data from other environments.
- Keep both `.env` files private. Compose supplies the browser with only `VITE_API_BASE_URL`. If you run Vite outside Docker, copy `frontend/.env.example` to `frontend/.env` for the same browser address.

## Run the stack

From the repository root, use this command for normal startup after the changes reach `origin/dev`.

```powershell
.\deploy-local.ps1
```

The launcher fetches `origin/dev`, switches to local `dev` and fast-forwards it. It stops if the working tree is dirty or local `dev` contains commits absent from the remote. It never stashes changes or resets your branch. It then builds the application images and starts all four services in the background. The first build can take several minutes.

To run a feature branch before merging, or to include uncommitted edits, use the current files without switching branches.

```powershell
.\deploy-local.ps1 -SkipPull
```

Run again after source changes to rebuild the affected image layers. Use `-NoCache` to rebuild without the Docker cache or `-SkipFrontend` to start only the API and its databases.

| Service | Local address |
| --- | --- |
| Praxis | http://localhost:5173 |
| FastAPI | http://localhost:8000/docs |
| API readiness | http://localhost:8000/health |
| PostgreSQL | `127.0.0.1:5433` by default |
| Qdrant | http://localhost:6333/dashboard and gRPC on `127.0.0.1:6334` |

The services bind to loopback. Compose uses `PRAXIS_POSTGRES_HOST_PORT` (default 5433) independently of any system-wide `POSTGRES_PORT`. To change the published port, set both values in `.env` to the same free port and rerun the launcher. The API container always uses `postgres:5432` and `http://qdrant:6333` internally. It runs schema migrations at startup. The application creates Qdrant collections when needed.

## Inspect and stop

```powershell
docker compose -f compose.local.yaml ps
docker compose -f compose.local.yaml logs --tail 60 backend frontend
docker compose -f compose.local.yaml down
```

The stop command preserves the `praxis-local_postgres_data` and `praxis-local_qdrant_data` volumes. To bring up just the databases for host development, run `docker compose -f compose.local.yaml up -d --wait postgres qdrant`.

A failed readiness check leaves the services available for inspection. Check `ps` and the failing service's logs, then rerun the launcher after correcting the issue.

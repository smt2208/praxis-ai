# Praxis Backend — Codebase Understanding Guide

> Audience: a backend developer who has never seen this repository.
> Scope: everything under `app/`, plus `Dockerfile`, `deploy.sh`, `requirements.txt`, `.env.example`.
> Every statement here was derived from the source; file references use repo-relative paths.
> Where the code does something non-obvious or questionable, it is flagged with **⚠ Gotcha**.

---

## Table of Contents

1. [What this system is](#1-what-this-system-is)
2. [Tech stack](#2-tech-stack)
3. [Architecture at a glance](#3-architecture-at-a-glance)
4. [Guided File-by-File Onboarding Tour & Repository Layout](#4-guided-file-by-file-onboarding-tour--repository-layout)
   - [4.1 The Guided File-by-File Reading Tour ("Read This Next")](#41-the-guided-file-by-file-reading-tour-read-this-next)
     - [Phase 1: Bootstrapping & Core Foundations (The Skeleton)](#phase-1-bootstrapping--core-foundations-the-skeleton)
     - [Phase 2: User Identity & Authentication Track](#phase-2-user-identity--authentication-track)
     - [Phase 3: The Core Chat & Streaming Pipeline (The Critical Path)](#phase-3-the-core-chat--streaming-pipeline-the-critical-path)
     - [Phase 4: Specialist Agent Teams & Tool Ecosystem](#phase-4-specialist-agent-teams--tool-ecosystem)
     - [Phase 5: Knowledge Base Ingestion Pipeline](#phase-5-knowledge-base-ingestion-pipeline)
     - [Phase 6: Conversations & Lifecycle Operations](#phase-6-conversations--lifecycle-operations)
   - [4.2 Repository Directory Tree & Component Catalogue](#42-repository-directory-tree--component-catalogue)
5. [Startup, configuration, and lifecycle](#5-startup-configuration-and-lifecycle)
6. [HTTP API reference](#6-http-api-reference)
7. [End-to-end flows](#7-end-to-end-flows)
8. [The multi-agent system (AI core)](#8-the-multi-agent-system)
9. [Prompt architecture](#9-prompt-architecture)
10. [Data layer: PostgreSQL, Qdrant, S3](#10-data-layer)
11. [Authentication, authorization & security](#11-authentication-authorization--security)
12. [Middleware, logging, error handling](#12-middleware-logging-error-handling)
13. [Background work & concurrency model](#13-background-work--concurrency-model)
14. [External services & integrations](#14-external-services--integrations)
15. [Conventions & patterns](#15-conventions--patterns)
16. [Known gotchas, inconsistencies & tech debt](#16-known-gotchas-inconsistencies--tech-debt)
17. [How to extend the system (recipes)](#17-how-to-extend-the-system)
18. [Running, deploying, debugging](#18-running-deploying-debugging)
19. [Glossary](#19-glossary)

---

## 1. What this system is

**Praxis** is a *stateless, hierarchical multi-agent chat backend*. A user chats with it over
Server-Sent Events (SSE). Behind one endpoint (`POST /api/v1/chat/stream`) a "CEO router"
decides which specialist team answers:

| Route (`primary_route`) | Team | Purpose |
|---|---|---|
| `general` (default) | General agent | Everyday Q&A, coding, current events via web search |
| `knowledge_team` | Knowledge team (CRAG) | RAG over documents the user uploaded to *this conversation* |
| `research_team` | Research team | Explicit deep research across arXiv / PubMed / Wikipedia / web |
| `vision_agent` | Vision agent | Image understanding (optionally cross-referenced with docs) |
| `follow_up` | Follow-up LLM | Greetings and rewrite/translate/shorten of the previous answer |

Around the agents sit: JWT auth with email verification, per-conversation document ingestion,
long-term user memory (Mem0), S3 image persistence, and auto-titling.

"Stateless" means **no process-local conversation state**: every request reloads history from
Postgres and rebuilds the LangGraph state from scratch (no LangGraph checkpointer is used).

---

## 2. Tech stack

| Concern | Technology | Where |
|---|---|---|
| Web framework | FastAPI + Uvicorn | `app/main.py` |
| DB driver | `asyncpg` (raw SQL, no ORM) | `app/db/*` |
| Relational DB | PostgreSQL (AWS RDS) | `app/db/migrations/schema.py` |
| Vector DB | Qdrant (dense + BM25 sparse hybrid) | `app/agents/tools/retriever.py`, `app/services/ingestion.py` |
| Agent orchestration | LangGraph `StateGraph` (+ sub-graphs) | `app/agents/` |
| LLM | OpenAI via `langchain-openai` (`gpt-5.4-mini-2026-03-17`, `gpt-5.4-nano`) | `app/config.py` |
| Embeddings | OpenAI `text-embedding-3-small` + FastEmbed `Qdrant/bm25` | ingestion & retriever |
| Long-term memory | Mem0 (self-hosted, backed by Qdrant) | `app/services/memory.py` |
| Web search | Firecrawl, Tavily, Exa (behind one tool) | `app/agents/tools/web_search.py` |
| Academic | arXiv (LangChain community), PubMed (E-utilities), Wikipedia | `app/agents/tools/academic.py`, `encyclopedia.py` |
| Doc parsing | PyMuPDF, python-docx (fast path); LlamaParse (fallback) | `app/services/ingestion.py` |
| Object storage | AWS S3 via `boto3` | `app/services/storage.py` |
| Email | Resend SDK | `app/services/email.py` |
| Auth | `python-jose` (JWT), `bcrypt` | `app/core/security.py` |
| Rate limiting | `slowapi` | `app/middleware/rate_limit.py` |
| Observability | LangSmith (`@traceable`), structured logs w/ request IDs | `app/core/logging.py` |
| Packaging | Docker (`python:3.11-slim`), `deploy.sh` on EC2 | root |

Model names live in two constants in `app/config.py`: `DEFAULT_MODEL` (reasoning/answering)
and `FAST_MODEL` (cheap utility calls: query expansion, search-provider routing, title
generation, Mem0's internal LLM).

---

## 3. Architecture at a glance

```mermaid
flowchart TB
    Client["Web client (SSE + REST)"]

    subgraph FastAPI["FastAPI app  (app/main.py)"]
        MW["Middleware: CORS → RequestLogging → SlowAPI"]
        subgraph Routers["routers/"]
            R_auth["auth"]
            R_conv["conversations"]
            R_chat["chat"]
            R_ing["ingest"]
            R_mem["memory"]
            R_health["health"]
        end
        subgraph Services["services/"]
            S_stream["chat_stream"]
            S_ing["ingestion"]
            S_mem["memory (Mem0)"]
            S_store["storage (S3)"]
            S_mail["email (Resend)"]
            S_chat["chat (auto-title)"]
            S_warm["warmup"]
        end
        subgraph Agents["agents/"]
            Orch["orchestrator (LangGraph)"]
            Router["router (CEO)"]
            Teams["teams: general | knowledge | research | vision"]
            Tools["tools: web_search | retriever | arxiv | pubmed | wikipedia | time"]
        end
        DB["db/ (asyncpg raw SQL)"]
    end

    PG[("PostgreSQL")]
    QD[("Qdrant\nchunks + mem0 collection")]
    S3[("AWS S3")]
    OAI["OpenAI API"]
    WS["Firecrawl / Tavily / Exa"]
    ACAD["arXiv / PubMed / Wikipedia"]
    LP["LlamaParse"]
    RS["Resend"]
    LS["LangSmith"]

    Client --> MW --> Routers
    R_chat --> S_stream --> Orch --> Router
    Orch --> Teams --> Tools
    Routers --> DB --> PG
    R_ing --> S_ing --> QD
    S_ing --> LP
    Tools --> QD
    Tools --> WS
    Tools --> ACAD
    Teams --> OAI
    S_mem --> QD
    S_store --> S3
    S_mail --> RS
    Orch -.traces.-> LS
```

**Layering rule** (followed consistently): `routers → services / agents → db`. Routers are
thin (validate, authorize, delegate). SQL lives only in `app/db/`. Business logic lives in
`app/services/` and `app/agents/`.

---

## 4. Guided File-by-File Onboarding Tour & Repository Layout

### 4.1 The Guided File-by-File Reading Tour ("Read This Next")

> **How to use this tour:** If you are a new developer opening this repository for the first time, do **NOT** browse files in alphabetical order or jump straight into agent prompts. The system is designed with strict dependency layering. Follow this exact 6-phase, 30-step sequential reading tour. Each step explains *why* you are reading the file, *what exact lines and symbols* to inspect, *how it hands off to the next file*, and *what gotchas* to watch out for.

```
Reading Journey Overview:
Phase 1: Bootstrapping & Core Foundations (Steps 1–9)
   │
   ├──▶ Phase 2: User Identity & Authentication (Steps 10–13)
   │
   ├──▶ Phase 3: The Core Chat & Streaming Pipeline (Steps 14–20)
   │       │
   │       └──▶ Phase 4: Specialist Agent Teams & Tool Ecosystem (Steps 21–26)
   │
   ├──▶ Phase 5: Knowledge Base Ingestion Pipeline (Step 27)
   │
   └──▶ Phase 6: Conversations & Lifecycle Operations (Steps 28–30)
```

---

#### Phase 1: Bootstrapping & Core Foundations (The Skeleton)

##### Step 1: [app/config.py](file:///e:/Running-projects/praxis-ai/app/config.py) — The Central Nervous System
* **Why read this first?** Every single module in Praxis imports from `config.py`. You cannot understand model choices, token limits, database targets, or external search fallbacks without understanding how settings are loaded.
* **What to inspect:**
  * Lines 12–13: Notice [DEFAULT_MODEL](file:///e:/Running-projects/praxis-ai/app/config.py#L12) (`"gpt-5.4-mini-2026-03-17"`) and [FAST_MODEL](file:///e:/Running-projects/praxis-ai/app/config.py#L13) (`"gpt-5.4-nano"`). These global constants govern which model performs heavy multi-agent reasoning versus cheap classification/expansion tasks.
  * Lines 16–73: [Settings](file:///e:/Running-projects/praxis-ai/app/config.py#L16-L73) class inheriting from `pydantic_settings.BaseSettings`. Note which variables are strictly required (`secret_key`, `postgres_*`, `qdrant_url`, `openai_api_key`) versus optional keys that enable graceful feature degradation (`firecrawl_api_key`, `tavily_api_key`, `exa_api_key`, `resend_api_key`, `aws_*`).
  * Lines 76–78: [get_settings()](file:///e:/Running-projects/praxis-ai/app/config.py#L76-L78) decorated with `@lru_cache` so that settings are instantiated and validated only once.
* **The Hand-off:** Now that you know how configuration is read from `.env`, let's see how logging is structured before any other component can emit output.
* **Next file to open:** [app/core/logging.py](file:///e:/Running-projects/praxis-ai/app/core/logging.py)

---

##### Step 2: [app/core/logging.py](file:///e:/Running-projects/praxis-ai/app/core/logging.py) — Observability & ContextVar Request Tracing
* **Why read this now?** `configure_logging()` is the very first function executed at the top of `app/main.py`. Without it, you cannot interpret server startup or request logs.
* **What to inspect:**
  * Line 29: Notice `_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")`. This standard Python `contextvars` container holds the current HTTP request ID across asynchronous coroutines without thread-local variables.
  * Lines 56–90: [PraxisFormatter](file:///e:/Running-projects/praxis-ai/app/core/logging.py#L56-L90). Notice how `record.request_id` is automatically pulled from `_request_id_var` and embedded into every log entry.
  * Lines 120–135: Notice `noisy_libs`. It silences verbose network libraries (`httpx`, `httpcore`, `openai`, `qdrant_client`, `asyncpg`) to `WARNING` so your console isn't flooded during chat turns.
* **The Hand-off:** Now that you understand how logs are stamped with request IDs, we need to understand the database structure before we can touch any user or conversation code.
* **Next file to open:** [app/db/migrations/schema.py](file:///e:/Running-projects/praxis-ai/app/db/migrations/schema.py)

---

##### Step 3: [app/db/migrations/schema.py](file:///e:/Running-projects/praxis-ai/app/db/migrations/schema.py) — The PostgreSQL Data Blueprint
* **Why read this now?** Praxis does **not** use an ORM (no SQLAlchemy, no Tortoise, no Django models). Everything is raw SQL. Reading `schema.py` gives you the mental schema of the whole database.
* **What to inspect:**
  * Lines 8–48: `_CREATE_TABLES_SQL`. Inspect the 5 foundational tables:
    1. `users`: UUID primary key, unique email, hashed password.
    2. `conversations`: Belongs to a user (`ON DELETE CASCADE`), title, timestamps.
    3. `messages`: Belongs to a conversation (`ON DELETE CASCADE`), role (`user`, `assistant`, `system`), text content.
    4. `refresh_tokens`: Opaque token string, expiry timestamp.
    5. `conversation_documents`: Tracks uploaded filenames per conversation.
  * Lines 50–85: Notice the incremental column migrations (`has_documents`, `is_verified`, `memory_enabled`, `metadata JSONB`).
  * Lines 87–100: Notice the performance indexes, especially `idx_messages_conversation_id_created` for fast history fetching and `idx_messages_metadata` GIN index for JSONB queries.
* **The Hand-off:** How are these DDL migrations applied, and how does the backend manage its connection pool?
* **Next file to open:** [app/db/connection.py](file:///e:/Running-projects/praxis-ai/app/db/connection.py) and [app/db/__init__.py](file:///e:/Running-projects/praxis-ai/app/db/__init__.py)

---

##### Step 4: [app/db/connection.py](file:///e:/Running-projects/praxis-ai/app/db/connection.py) & [app/db/__init__.py](file:///e:/Running-projects/praxis-ai/app/db/__init__.py) — Connection Pooling & Database Façade
* **Why read this now?** You need to understand how the async connection pool is born during startup and how database functions are exported.
* **What to inspect:**
  * In `connection.py` lines 12–31: [init_db_pool()](file:///e:/Running-projects/praxis-ai/app/db/connection.py#L12-L31). It initializes an `asyncpg.create_pool` with `min_size=2` and `max_size=10`. Notice line 30: it acquires a single connection to run `run_migrations(conn)` idempotently before serving traffic.
  * In `app/db/__init__.py`: Notice how it re-exports all CRUD functions from `users.py`, `conversations.py`, `messages.py`, `documents.py`, and `refresh_tokens.py`.
  * **Architectural Rule:** Callers throughout `app/` should always write `from app.db import save_message` and never import internal DB files directly.
* **The Hand-off:** Before we can look at the API endpoints that query this database, how do we verify who is making the request? Let's check security utilities.
* **Next file to open:** [app/core/security.py](file:///e:/Running-projects/praxis-ai/app/core/security.py)

---

##### Step 5: [app/core/security.py](file:///e:/Running-projects/praxis-ai/app/core/security.py) — Cryptography, Passwords & Token Lifecycle
* **Why read this now?** This file has zero framework dependencies and handles the dual-token strategy.
* **What to inspect:**
  * Lines 26–38: [hash_password()](file:///e:/Running-projects/praxis-ai/app/core/security.py#L26-L30) and [verify_password()](file:///e:/Running-projects/praxis-ai/app/core/security.py#L33-L38) using `bcrypt`.
  * Lines 43–63: [create_access_token()](file:///e:/Running-projects/praxis-ai/app/core/security.py#L43-L63). Generates a short-lived (30 min) signed JWT with payload `{"sub": user_id, "email": email, "type": "access", "exp": ...}`.
  * Lines 65–77: [decode_access_token()](file:///e:/Running-projects/praxis-ai/app/core/security.py#L65-L77). Guards against spoofing by asserting `payload.get("type") == "access"`.
  * Lines 82–99: [create_refresh_token()](file:///e:/Running-projects/praxis-ai/app/core/security.py#L82-L99). Generates an **opaque 64-byte random string** (`secrets.token_urlsafe(64)`), valid for 7 days.
  * **Key Concept:** Why is refresh token opaque instead of a JWT? Because it is stored in PostgreSQL and can be revoked instantly on logout.
* **The Hand-off:** How does FastAPI inject this authenticated user and the DB pool into HTTP endpoints?
* **Next file to open:** [app/core/dependencies.py](file:///e:/Running-projects/praxis-ai/app/core/dependencies.py)

---

##### Step 6: [app/core/dependencies.py](file:///e:/Running-projects/praxis-ai/app/core/dependencies.py) — FastAPI Request-Scoped Injection
* **Why read this now?** This is the single source of truth for FastAPI `Depends()` injection across all routers.
* **What to inspect:**
  * Lines 18–20: [get_pool()](file:///e:/Running-projects/praxis-ai/app/core/dependencies.py#L18-L20) extracts `request.app.state.db_pool`.
  * Lines 23–46: [get_current_user()](file:///e:/Running-projects/praxis-ai/app/core/dependencies.py#L23-L46) uses `HTTPBearer()`, decodes the JWT access token, and returns a lightweight dictionary: `{"id": user_id, "email": payload.get("email")}`.
  * **Performance Insight:** Notice that `get_current_user` does **not query the database** on each request. It trusts the cryptographically signed JWT claim, saving a database round-trip on every chat chunk or message call!
* **The Hand-off:** What happens between an inbound HTTP socket connection and the router? Let's check the middlewares.
* **Next file to open:** [app/middleware/request_logging.py](file:///e:/Running-projects/praxis-ai/app/middleware/request_logging.py) and [app/middleware/rate_limit.py](file:///e:/Running-projects/praxis-ai/app/middleware/rate_limit.py)

---

##### Step 7: [app/middleware/request_logging.py](file:///e:/Running-projects/praxis-ai/app/middleware/request_logging.py) & [app/middleware/rate_limit.py](file:///e:/Running-projects/praxis-ai/app/middleware/rate_limit.py) — Inbound Interception
* **Why read this now?** These middlewares intercept all incoming requests before router code executes.
* **What to inspect:**
  * In `request_logging.py` lines 41–85: [RequestLoggingMiddleware](file:///e:/Running-projects/praxis-ai/app/middleware/request_logging.py#L31-L86). It reads or generates an `X-Request-ID`, sets it in `_request_id_var`, logs `→ METHOD path`, measures time-to-first-byte, and sets the `X-Request-ID` response header.
  * In `rate_limit.py` lines 28–45: [limiter](file:///e:/Running-projects/praxis-ai/app/middleware/rate_limit.py#L49) uses `_get_user_or_ip()`. If an `Authorization: Bearer` header is present, it keys the limit by `user:{sub}`. If not, it falls back to client IP via `get_remote_address`.
* **The Hand-off:** Before the application boots and listens for requests, how does it avoid the first-query latency penalty?
* **Next file to open:** [app/services/warmup.py](file:///e:/Running-projects/praxis-ai/app/services/warmup.py)

---

##### Step 8: [app/services/warmup.py](file:///e:/Running-projects/praxis-ai/app/services/warmup.py) — Cold-Start Elimination
* **Why read this now?** Sparse BM25 embedding models and Mem0 instances take 1.5 to 3 seconds to initialize on first use.
* **What to inspect:**
  * Lines 15–24: `_warmup_fastembed()` initializes `FastEmbedSparse(model_name="Qdrant/bm25")`.
  * Lines 26–33: `_warmup_mem0()` instantiates the Mem0 singleton and verifies Qdrant connectivity.
  * Lines 36–52: [warmup_all_services()](file:///e:/Running-projects/praxis-ai/app/services/warmup.py#L36-L52) runs both tasks concurrently in worker threads (`asyncio.to_thread`) during application startup.
* **The Hand-off:** Now you have examined every building block! It is time to look at the master file that connects them all into a running FastAPI server.
* **Next file to open:** [app/main.py](file:///e:/Running-projects/praxis-ai/app/main.py)

---

##### Step 9: [app/main.py](file:///e:/Running-projects/praxis-ai/app/main.py) — The Application Entrypoint & Lifespan
* **Why read this now?** You now have the exact background needed to appreciate every line of the application lifecycle.
* **What to inspect:**
  * Lines 18–20: `configure_logging()` is invoked immediately, before any router imports can emit raw logs.
  * Lines 47–71: The async [lifespan(app)](file:///e:/Running-projects/praxis-ai/app/main.py#L47-L71) context manager:
    1. Sets environment variables for OpenAI and LangSmith tracing.
    2. Initializes the database pool and runs migrations via `init_db_pool()`.
    3. Warms up machine learning models via `warmup_all_services()`.
    4. Yields to serve HTTP requests.
    5. Closes the database pool on graceful shutdown.
  * Lines 93–119: Global error handlers: `global_exception_handler` and `http_exception_handler` sanitize tracebacks and return clean, user-friendly JSON messages.
  * Lines 121–134: Middleware registration order (CORS, SlowAPI, RequestLogging) and inclusion of the six APIRouters.
* **The Hand-off:** Foundation phase is complete! Now we enter the functional feature tracks. First: User Identity & Auth.
* **Next file to open:** [app/schemas/auth.py](file:///e:/Running-projects/praxis-ai/app/schemas/auth.py)

---

#### Phase 2: User Identity & Authentication Track

##### Step 10: [app/schemas/auth.py](file:///e:/Running-projects/praxis-ai/app/schemas/auth.py) — Auth Data Contracts
* **Why read this now?** Before reading auth business logic, see what payloads the frontend must send.
* **What to inspect:**
  * [RegisterRequest](file:///e:/Running-projects/praxis-ai/app/schemas/auth.py#L9-L12): Email validation, minimum 8 character password, optional full name.
  * [TokenResponse](file:///e:/Running-projects/praxis-ai/app/schemas/auth.py#L20-L25): `access_token`, `refresh_token`, and the `needs_verification` boolean.
  * [UpdateProfileRequest](file:///e:/Running-projects/praxis-ai/app/schemas/auth.py#L65-L73): Validates age (1–120) and string lengths.
* **The Hand-off:** Now see how these fields are stored and verified in PostgreSQL.
* **Next file to open:** [app/db/users.py](file:///e:/Running-projects/praxis-ai/app/db/users.py) and [app/db/refresh_tokens.py](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py)

---

##### Step 11: [app/db/users.py](file:///e:/Running-projects/praxis-ai/app/db/users.py) & [app/db/refresh_tokens.py](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py) — Auth Queries
* **Why read this now?** These modules contain all raw SQL statements for users and sessions.
* **What to inspect:**
  * In `users.py`:
    * [create_user()](file:///e:/Running-projects/praxis-ai/app/db/users.py#L10-L19): Inserts email, hashed password, and full name.
    * [verify_email_token()](file:///e:/Running-projects/praxis-ai/app/db/users.py#L51-L65): Sets `is_verified = TRUE` and nullifies the token in a single atomic update.
    * [reset_user_password()](file:///e:/Running-projects/praxis-ai/app/db/users.py#L100-L119): Checks token expiration against `NOW() AT TIME ZONE 'utc'` and updates the password hash.
  * In `refresh_tokens.py`:
    * [save_refresh_token()](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py#L10-L18) and [get_refresh_token()](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py#L21-L35) (filters out expired tokens).
    * [delete_refresh_token()](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py#L38-L50) (single device logout) vs [delete_all_user_refresh_tokens()](file:///e:/Running-projects/praxis-ai/app/db/refresh_tokens.py#L53-L58) (all devices logout).
* **The Hand-off:** When a user registers or resets their password, how is the email dispatched?
* **Next file to open:** [app/services/email.py](file:///e:/Running-projects/praxis-ai/app/services/email.py) and [app/templates/](file:///e:/Running-projects/praxis-ai/app/templates)

---

##### Step 12: [app/services/email.py](file:///e:/Running-projects/praxis-ai/app/services/email.py) & [app/templates/](file:///e:/Running-projects/praxis-ai/app/templates) — Transactional Email Service
* **Why read this now?** Understand how verification links are formed and dispatched.
* **What to inspect:**
  * Lines 16–55: [send_verification_email()](file:///e:/Running-projects/praxis-ai/app/services/email.py#L16-L55). Inspect lines 30–35: if `RESEND_API_KEY` is missing (such as in local dev), it prints a masked verification link to stdout instead of throwing an error.
  * Lines 58–70: `_build_email_html()` loads [app/templates/verify_email.html](file:///e:/Running-projects/praxis-ai/app/templates/verify_email.html) and substitutes `{{VERIFY_URL}}`.
* **The Hand-off:** Now see how the router combines schemas, database queries, and background email tasks.
* **Next file to open:** [app/routers/auth.py](file:///e:/Running-projects/praxis-ai/app/routers/auth.py)

---

##### Step 13: [app/routers/auth.py](file:///e:/Running-projects/praxis-ai/app/routers/auth.py) — The Auth API Controller
* **Why read this now?** This file ties Phase 2 together into 9 clean REST endpoints.
* **What to inspect:**
  * Lines 64–99: `register()`. Notice `background_tasks.add_task(send_verification_email, body.email, token)` — the email sends in the background, keeping registration response fast.
  * Lines 116–145: `login()`. Validates password in a thread pool (`asyncio.to_thread(verify_password, ...)`), then asserts `user["is_verified"]` before issuing tokens.
  * Lines 147–176: `refresh()`. Implements **refresh token rotation**: the submitted refresh token is permanently deleted and a brand-new access/refresh pair is issued.
  * Lines 243–270: `forgot_password()`. Notice the anti-enumeration defense: it always returns `200 OK` with the exact same message regardless of whether the email exists.
* **The Hand-off:** Authentication is complete. Now let's enter the heart of Praxis: The Chat & Multi-Agent Engine.
* **Next file to open:** [app/schemas/chat.py](file:///e:/Running-projects/praxis-ai/app/schemas/chat.py) and [app/schemas/conversations.py](file:///e:/Running-projects/praxis-ai/app/schemas/conversations.py)

---

#### Phase 3: The Core Chat & Streaming Pipeline (The Critical Path)

##### Step 14: [app/schemas/chat.py](file:///e:/Running-projects/praxis-ai/app/schemas/chat.py) & [app/schemas/conversations.py](file:///e:/Running-projects/praxis-ai/app/schemas/conversations.py) — Chat Data Contracts
* **Why read this now?** You need to know the payload shape for sending messages and receiving conversation history.
* **What to inspect:**
  * In `chat.py`: [ChatRequest](file:///e:/Running-projects/praxis-ai/app/schemas/chat.py#L9-L13) (`conversation_id: str`, `message: str = ""`, `images: list[str] = []`). Notice `message` is optional if images are provided.
  * In `chat.py`: [MessageResponse](file:///e:/Running-projects/praxis-ai/app/schemas/chat.py#L16-L22) contains `role`, `content`, `images` list, and `metadata` dict (which holds image summaries).
  * In `conversations.py`: `ConversationListItem` with `title`, `created_at`, `updated_at`.
* **The Hand-off:** How are conversations and chat messages loaded and saved in Postgres?
* **Next file to open:** [app/db/conversations.py](file:///e:/Running-projects/praxis-ai/app/db/conversations.py) and [app/db/messages.py](file:///e:/Running-projects/praxis-ai/app/db/messages.py)

---

##### Step 15: [app/db/conversations.py](file:///e:/Running-projects/praxis-ai/app/db/conversations.py) & [app/db/messages.py](file:///e:/Running-projects/praxis-ai/app/db/messages.py) — Conversation Storage & Message CTEs
* **Why read this now?** These files manage session ownership and the history SQL query that feeds the LLM.
* **What to inspect:**
  * In `conversations.py`:
    * [verify_conversation_ownership()](file:///e:/Running-projects/praxis-ai/app/db/conversations.py#L60-L66): The core multi-tenant security barrier.
    * [get_conversations_by_user()](file:///e:/Running-projects/praxis-ai/app/db/conversations.py#L18-L46): Notice lines 24–35 auto-pruning empty, document-less conversations older than 1 hour.
  * In `messages.py`:
    * [get_history()](file:///e:/Running-projects/praxis-ai/app/db/messages.py#L11-L47): **Study this query closely.** It uses a Common Table Expression (`WITH recent_messages AS (...)`) to fetch the last N messages in `DESC` order using index, then re-sorts them `ASC` so the agent receives chronological history!
    * [save_message()](file:///e:/Running-projects/praxis-ai/app/db/messages.py#L49-L74): Inserts the message and bumps `conversations.updated_at` inside an atomic transaction.
* **The Hand-off:** Now see the HTTP controller that receives the user's message and opens an SSE stream.
* **Next file to open:** [app/routers/chat.py](file:///e:/Running-projects/praxis-ai/app/routers/chat.py)

---

##### Step 16: [app/routers/chat.py](file:///e:/Running-projects/praxis-ai/app/routers/chat.py) — Inbound SSE Chat Controller
* **Why read this now?** `POST /api/v1/chat/stream` is the primary entrypoint for the entire user experience.
* **What to inspect:**
  * Line 28: `@limiter.limit("7/minute")` restricts chat throughput per user.
  * Lines 52–54: Validates conversation ownership (returns `404` if not owned).
  * Lines 56–62: **Look at this concurrency pattern:**
    ```python
    history, has_documents, mem_enabled, user_profile = await asyncio.gather(
        get_history(pool, body.conversation_id, limit=30),
        get_conversation_has_documents(pool, body.conversation_id),
        get_memory_enabled(pool, current_user["id"]),
        get_user_by_id(pool, current_user["id"]),
    )
    ```
    Four database lookups run concurrently to minimize time-to-first-token.
  * Lines 86–97: Returns a Starlette `StreamingResponse` with headers `Cache-Control: no-cache` and `X-Accel-Buffering: no` (disabling Nginx reverse-proxy buffering).
* **The Hand-off:** The router delegates the generator to `stream_chat_response()`. Now open the streaming coordinator!
* **Next file to open:** [app/services/chat_stream.py](file:///e:/Running-projects/praxis-ai/app/services/chat_stream.py)

---

##### Step 17: [app/services/chat_stream.py](file:///e:/Running-projects/praxis-ai/app/services/chat_stream.py) — The SSE Streaming Coordinator
* **Why read this now?** This is the operational core of Praxis. It coordinates S3 image uploads, LLM token streaming, client disconnect detection, and database persistence.
* **What to inspect:**
  * Lines 26–35: `_track_background_task()`. Retains strong references to background asyncio tasks so Python's garbage collector doesn't cancel them mid-run.
  * Lines 90–115: Background upload of base64 images to AWS S3 and saving S3 URLs into the user message metadata.
  * Lines 117–148: The main event loop consuming `astream_graph_events()`:
    * Notice line 131: `if await request.is_disconnected(): break`. If the user closes their browser tab, the stream terminates immediately, preventing wasted OpenAI generation costs!
  * Lines 154–183: **The `finally` block with `asyncio.shield`:** Even if the client drops the TCP connection, `save_message()` is shielded so the assistant's partial or full answer is never lost from the database.
  * Lines 184–200: Schedules post-response background tasks:
    * [store_memories_background()](file:///e:/Running-projects/praxis-ai/app/services/memory.py#L120-L127) (only when memory is enabled and conversation has NO documents).
    * [auto_generate_title()](file:///e:/Running-projects/praxis-ai/app/services/chat.py#L20-L33) (if the conversation is still named `"New Conversation"`).
* **The Hand-off:** How does `astream_graph_events` prepare the prompt context for the AI?
* **Next file to open:** [app/agents/context.py](file:///e:/Running-projects/praxis-ai/app/agents/context.py)

---

##### Step 18: [app/agents/context.py](file:///e:/Running-projects/praxis-ai/app/agents/context.py) — Prompt Context Engineering
* **Why read this now?** Understand how raw database records are converted into prompt context blocks for the agents.
* **What to inspect:**
  * Lines 9–58: [format_history()](file:///e:/Running-projects/praxis-ai/app/agents/context.py#L9-L58). Formats the last N messages into `USER: ... \n ASSISTANT: ...`. Flattens multimodal content and caps messages at 500 characters to prevent prompt blowouts.
  * Lines 60–73: [build_doc_context()](file:///e:/Running-projects/praxis-ai/app/agents/context.py#L60-L73). Tells the router whether documents are attached to this conversation.
  * Lines 75–91: [build_image_context()](file:///e:/Running-projects/praxis-ai/app/agents/context.py#L75-L91). Tells the router how many images are present and whether documents coexist.
  * Lines 93–114: [build_user_profile_context()](file:///e:/Running-projects/praxis-ai/app/agents/context.py#L93-L114). Formats user profile attributes (name, age, profession, city, country) into prompt context.
* **The Hand-off:** How does the system determine *which specialist agent* should answer the query?
* **Next file to open:** [app/agents/prompts/orchestrator.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/orchestrator.py) and [app/agents/router.py](file:///e:/Running-projects/praxis-ai/app/agents/router.py)

---

##### Step 19: [app/agents/prompts/orchestrator.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/orchestrator.py) & [app/agents/router.py](file:///e:/Running-projects/praxis-ai/app/agents/router.py) — The CEO Router
* **Why read this now?** This is the decision engine that routes queries to the correct specialist department.
* **What to inspect:**
  * In `prompts/orchestrator.py`: Read `ROUTER_SYSTEM` to understand the priority ranking: `vision_agent` > `knowledge_team` (only with docs) > `research_team` (explicit only) > `follow_up` > `general` (default).
  * In `router.py`: Study [resolve_route()](file:///e:/Running-projects/praxis-ai/app/agents/router.py#L157-L200) for its 4-tier routing strategy:
    1. **Tier 1 (Fast-path Regex):** Lines 75–101 `_fast_route()`. Instant match for greetings (`"hi"`, `"thanks"`), rephrase requests (`"make it shorter"`), or research phrases (0 ms, zero API cost).
    2. **Tier 2 (Structured LLM Call):** Lines 182–195. Invokes `router_llm` with Pydantic structured output [RouteDecision](file:///e:/Running-projects/praxis-ai/app/agents/router.py#L31-L38).
    3. **Tier 3 (Python Hard Gates):** Lines 115–130 `_apply_hard_gates()`. **Crucial security barrier:** Python code asserts that `knowledge_team` can NEVER be reached without documents, and `vision_agent` can NEVER be reached without images. Prompt injection cannot bypass this!
    4. **Tier 4 (Crash-proof Fallback):** Any routing exception safely falls back to `"general"`.
* **The Hand-off:** Now you are ready to see the master multi-agent LangGraph workflow.
* **Next file to open:** [app/agents/orchestrator.py](file:///e:/Running-projects/praxis-ai/app/agents/orchestrator.py)

---

##### Step 20: [app/agents/orchestrator.py](file:///e:/Running-projects/praxis-ai/app/agents/orchestrator.py) — The Master LangGraph StateGraph
* **Why read this now?** This is the master coordinator graph that connects the CEO router to every specialist team.
* **What to inspect:**
  * Lines 73–101: [OrchestratorState](file:///e:/Running-projects/praxis-ai/app/agents/orchestrator.py#L73-L101) TypedDict. Represents the state passed between nodes in the graph.
  * Lines 274–310: `_build_orchestrator_graph()`. Look at how the `StateGraph` is compiled:
    * Nodes: `ceo_router`, `knowledge_team`, `research_team`, `general`, `vision_agent`, `follow_up`.
    * Edges: `START -> ceo_router -> conditional_edge(select_route) -> specialist_node -> END`.
  * Lines 317–383: [astream_graph_events()](file:///e:/Running-projects/praxis-ai/app/agents/orchestrator.py#L317-L383).
    * Pulls long-term user memories via `retrieve_memories(user_id, query)`.
    * Extracts prior image summaries via `_extract_image_summaries_from_history()`.
    * Runs `orchestrator_graph.astream(initial_state, stream_mode="custom")`.
    * Yields real-time events (`agent_start`, `token`, `done`).
* **The Hand-off:** The orchestrator dispatches queries to specialist teams. Let's inspect each specialist team and their tools!
* **Next file to open:** [app/agents/prompts/general.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/general.py) and [app/agents/teams/general.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/general.py)

---

#### Phase 4: Specialist Agent Teams & Tool Ecosystem

##### Step 21: [app/agents/prompts/general.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/general.py) & [app/agents/teams/general.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/general.py) — The General Web Agent
* **Why read this now?** General Agent handles ~80% of all user queries (everyday knowledge, coding, math, and current events).
* **What to inspect:**
  * In `prompts/general.py`: `GENERAL_SYSTEM` prompt. Note the **Real-Time Web Search Mandate**: for news, live scores, prices, or recent dates, it is commanded to invoke `web_search` first.
  * In `teams/general.py`:
    * Lines 35–38: `_llm.bind_tools([web_search_tool])`. Uses native OpenAI JSON tool calling.
    * Lines 56–73: `_build_general_graph()`. Notice the clean sub-graph: `call_model -> tools_condition -> tools -> call_model`.
    * Lines 80–131: [astream_general_agent()](file:///e:/Running-projects/praxis-ai/app/agents/teams/general.py#L80-L131). Injects localized time via `get_current_time_str(user_tz)`. **Notice lines 112–122:** It discards internal `ToolMessage` and tool-call chunks so only synthesized text streams to the user!
* **The Hand-off:** How does `web_search_tool` work?
* **Next file to open:** [app/agents/tools/web_search.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/web_search.py)

---

##### Step 22: [app/agents/tools/web_search.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/web_search.py) — The Multi-Engine Web Search Subgraph
* **Why read this now?** Praxis's web search is not a simple API wrapper. It is a full 3-node LangGraph subgraph (`router -> search -> synthesize`) packaged into a single tool!
* **What to inspect:**
  * Lines 247–316: `router_node`. Examines available API keys and query semantics:
    * Breaking news / weather / prices → selects **Firecrawl**.
    * Deep tech / benchmarks / architecture → selects **Exa**.
    * General knowledge / comparisons → selects **Tavily**.
  * Lines 318–350: `search_node`. Executes the active provider with an **ordered multi-provider fallback cascade**. If Firecrawl fails or hits rate limit, it automatically tries Tavily, then Exa!
  * Lines 352–395: `synthesize_node`. Deduplicates search results by URL and formats clean Markdown links with 800-character snippets.
* **The Hand-off:** Now let's see how Praxis handles internal document RAG.
* **Next file to open:** [app/agents/prompts/knowledge.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/knowledge.py), [app/agents/tools/retriever.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/retriever.py), and [app/agents/teams/knowledge.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/knowledge.py)

---

##### Step 23: [app/agents/prompts/knowledge.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/knowledge.py), [app/agents/tools/retriever.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/retriever.py) & [app/agents/teams/knowledge.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/knowledge.py) — Corrective RAG (CRAG)
* **Why read this now?** This department handles private document question answering.
* **What to inspect:**
  * In `tools/retriever.py`:
    * Lines 24–40: `_is_global_query()`. Detects global summary requests ("summarize this", "overview", "key points").
    * Lines 95–142: If global, `_fetch_all_chunks()` scrolls **all** conversation chunks from Qdrant up to `max_context_chars`. If specific, it runs top-10 hybrid vector search.
  * In `teams/knowledge.py`:
    * Lines 127–148: `_expand_queries()`. Uses `FAST_MODEL` to generate 2 alternative queries for higher retrieval recall.
    * Lines 257–291: The CRAG subgraph:
      `rewrite -> retrieve -> evaluate -> (is_sufficient?) -> synthesize / web_fallback`.
    * Lines 202–209: `evaluate_node`. If document chunks don't have enough information, it routes to `web_fallback` to search the web for missing context!
* **The Hand-off:** How does deep academic and medical research work?
* **Next file to open:** [app/agents/prompts/research.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/research.py), [app/agents/tools/academic.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/academic.py), [app/agents/tools/encyclopedia.py](file:///e:/Running-projects/praxis-ai/app/agents/tools/encyclopedia.py), and [app/agents/teams/research.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/research.py)

---

##### Step 24: Deep Research Department & Academic Tools
* **Why read this now?** Understand multi-step investigation across ArXiv, PubMed, Wikipedia, and the web.
* **What to inspect:**
  * In `tools/academic.py`: ArXiv tool (`ArxivQueryRun`) and native async PubMed tool querying NCBI E-utilities via `httpx.AsyncClient`.
  * In `tools/encyclopedia.py`: Native async Wikipedia search API wrapper.
  * In `teams/research.py`:
    * Lines 64–87: `planner_node` generates a 3-step checklist.
    * Lines 89–128: `researcher_node` uses `create_agent` with ArXiv, PubMed, Wikipedia, and Web search tools. Notice `findings: Annotated[list[str], operator.add]` accumulating research evidence across iterations.
    * Lines 130–141: `reporter_node` synthesizes findings into an executive-grade Markdown report.
* **The Hand-off:** How does Praxis handle image inputs and OCR?
* **Next file to open:** [app/agents/prompts/vision.py](file:///e:/Running-projects/praxis-ai/app/agents/prompts/vision.py), [app/services/storage.py](file:///e:/Running-projects/praxis-ai/app/services/storage.py), and [app/agents/teams/vision.py](file:///e:/Running-projects/praxis-ai/app/agents/teams/vision.py)

---

##### Step 25: Vision Understanding & S3 Storage
* **Why read this now?** Understand how base64 images are uploaded to AWS S3 and analyzed by multimodal models.
* **What to inspect:**
  * In `services/storage.py`: [upload_images_to_s3()](file:///e:/Running-projects/praxis-ai/app/services/storage.py#L106-L132) decodes base64 data URIs and saves images under `chat-images/{conversation_id}/`.
  * In `teams/vision.py`:
    * Lines 39–73: `_prepare_vision_messages()` constructs LangChain multimodal content blocks (`{"type": "image_url", ...}`).
    * **Cross-modal feature:** Notice line 50: if documents are present in this conversation, document context is injected so the vision agent can cross-reference screenshots with uploaded PDFs!
* **The Hand-off:** How does the assistant remember facts about the user across conversations?
* **Next file to open:** [app/services/memory.py](file:///e:/Running-projects/praxis-ai/app/services/memory.py) and [app/routers/memory.py](file:///e:/Running-projects/praxis-ai/app/routers/memory.py)

---

##### Step 26: [app/services/memory.py](file:///e:/Running-projects/praxis-ai/app/services/memory.py) & [app/routers/memory.py](file:///e:/Running-projects/praxis-ai/app/routers/memory.py) — Long-Term Memory (Mem0)
* **Why read this now?** Mem0 gives Praxis persistent memory across sessions.
* **What to inspect:**
  * In `services/memory.py`:
    * Lines 27–59: `_get_memory()` builds the Mem0 `Memory` instance backed by Qdrant collection `praxis_memories`.
    * Lines 65–99: [retrieve_memories()](file:///e:/Running-projects/praxis-ai/app/services/memory.py#L65-L99) retrieves top-5 user facts for the prompt.
    * Lines 101–127: [store_memories_background()](file:///e:/Running-projects/praxis-ai/app/services/memory.py#L120-L127) asynchronously extracts new facts from the turn in a worker thread.
  * In `routers/memory.py`:
    * `PATCH /api/v1/memory/toggle` toggles memory on/off per user.
    * `DELETE /api/v1/memory` purges all stored memories for the user.
* **The Hand-off:** How do documents get uploaded and indexed for the Knowledge Team?
* **Next file to open:** [app/schemas/ingest.py](file:///e:/Running-projects/praxis-ai/app/schemas/ingest.py), [app/db/documents.py](file:///e:/Running-projects/praxis-ai/app/db/documents.py), [app/services/ingestion.py](file:///e:/Running-projects/praxis-ai/app/services/ingestion.py), and [app/routers/ingest.py](file:///e:/Running-projects/praxis-ai/app/routers/ingest.py)

---

#### Phase 5: Knowledge Base Ingestion Pipeline

##### Step 27: The Complete Ingestion Pipeline
* **Why read this now?** Understand how files are downloaded, parsed, chunked, and embedded into Qdrant.
* **What to inspect:**
  * In `schemas/ingest.py` and `db/documents.py`:
    * Notice `check_document_exists`: duplicate filenames in the same conversation are rejected with `409 Conflict`.
  * In `routers/ingest.py`:
    * `POST /api/v1/ingest`: Remote URL ingestion.
    * `POST /api/v1/ingest/file`: Multipart file upload (PDF, DOCX, PPTX, TXT, MD up to 20MB).
  * In `services/ingestion.py`:
    * Lines 41–75: `_validate_safe_url()`: **SSRF protection.** Validates IP resolution and strictly blocks loopback, private subnets, and AWS metadata (`169.254.169.254`).
    * Lines 197–230: [parse_document()](file:///e:/Running-projects/praxis-ai/app/services/ingestion.py#L197-L230): **Smart two-path parsing.** Tries local C-level extraction first (`PyMuPDF` for PDF, `python-docx` for Word) in milliseconds for zero cost. If local extraction yields no text (scanned PDF), it falls back to `LlamaParse` cloud OCR.
    * Lines 234–251: `chunk_texts()` splits text into 800-character chunks with 100-character overlap.
    * Lines 255–274: `store_documents()` computes dense embeddings (OpenAI `text-embedding-3-small`) and sparse embeddings (FastEmbed BM25) and upserts to Qdrant.
* **The Hand-off:** How are conversations managed, titled, and deleted?
* **Next file to open:** [app/services/chat.py](file:///e:/Running-projects/praxis-ai/app/services/chat.py) and [app/routers/conversations.py](file:///e:/Running-projects/praxis-ai/app/routers/conversations.py)

---

#### Phase 6: Conversations & Lifecycle Operations

##### Step 28: [app/services/chat.py](file:///e:/Running-projects/praxis-ai/app/services/chat.py) & [app/routers/conversations.py](file:///e:/Running-projects/praxis-ai/app/routers/conversations.py) — Lifecycle & Cleanup
* **Why read this now?** Complete the conversation lifecycle loop.
* **What to inspect:**
  * In `services/chat.py`: [auto_generate_title()](file:///e:/Running-projects/praxis-ai/app/services/chat.py#L20-L33) uses `FAST_MODEL` to generate a 3–5 word sidebar title from the user's first prompt.
  * In `routers/conversations.py`:
    * `GET /api/v1/conversations`: Lists conversations.
    * `GET /api/v1/conversations/{id}/messages`: Returns message history with image URLs.
    * `DELETE /api/v1/conversations/{id}`: **Study lines 102–123.** Executes a clean two-phase purge: deletes Qdrant vector chunks and S3 images *before* deleting the PostgreSQL conversation row!
* **The Hand-off:** How is the health of the entire system probed in production?
* **Next file to open:** [app/routers/health.py](file:///e:/Running-projects/praxis-ai/app/routers/health.py)

---

##### Step 29: [app/routers/health.py](file:///e:/Running-projects/praxis-ai/app/routers/health.py) — Cluster Health Probing
* **Why read this now?** Used by AWS Application Load Balancers and ECS/Kubernetes readiness probes.
* **What to inspect:**
  * Tests PostgreSQL connectivity (`SELECT 1`).
  * Tests Qdrant vector store connectivity (`client.get_collections()`).
  * Returns `200 OK` with `"status": "healthy"`, or `503 Service Unavailable` with `"status": "degraded"`.
* **The Hand-off:** Finally, how is this entire application packaged into a Docker container and deployed?
* **Next file to open:** [Dockerfile](file:///e:/Running-projects/praxis-ai/Dockerfile) and [deploy.sh](file:///e:/Running-projects/praxis-ai/deploy.sh)

---

##### Step 30: [Dockerfile](file:///e:/Running-projects/praxis-ai/Dockerfile) & [deploy.sh](file:///e:/Running-projects/praxis-ai/deploy.sh) — Packaging & Production Deployment
* **Why read this now?** Understand runtime parameters, OS packages, and deployment commands.
* **What to inspect:**
  * In `Dockerfile`: Base image `python:3.11-slim`. Installs `build-essential` and `libpq-dev` for `asyncpg`. Notice the CMD: `--timeout-keep-alive 300` keeps TCP connections open up to 5 minutes so deep research iterations don't disconnect.
  * In `deploy.sh`: Builds image `praxis-backend`, stops existing container, runs container with `--restart unless-stopped` passing `.env`, and verifies state is `running`.

---

### 4.2 Repository Directory Tree & Component Catalogue

```
praxis-ai/
├── app/
│   ├── main.py                  FastAPI app, lifespan, middleware, exception handlers
│   ├── config.py                Settings (pydantic-settings) + model-name constants
│   ├── core/                    Cross-cutting, framework-light utilities
│   │   ├── security.py          bcrypt + JWT + opaque refresh tokens (pure functions)
│   │   ├── dependencies.py      FastAPI Depends(): get_pool, get_current_user
│   │   ├── logging.py           Formatter, request-id ContextVar, log-level config
│   │   ├── llm.py               Lazy, cached ChatOpenAI & structured-output factories
│   │   └── http_client.py       Shared pooled httpx.AsyncClient + graceful shutdown
│   ├── middleware/
│   │   ├── rate_limit.py        slowapi limiter keyed by user-id or IP
│   │   └── request_logging.py   X-Request-ID propagation + access log
│   ├── routers/                 HTTP layer (one file per resource)
│   ├── schemas/                 Pydantic request/response models
│   ├── services/                Business logic that isn't agent-specific
│   │   └── vector_store.py      Cached QdrantClient, dense/sparse embeddings & store
│   ├── db/                      All SQL + migrations
│   │   └── migrations/schema.py Idempotent DDL list
│   ├── agents/                  The AI core
│   │   ├── orchestrator.py      Top-level LangGraph + SSE event stream
│   │   ├── router.py            CEO routing (regex fast-path → LLM → hard gates)
│   │   ├── types.py             Canonical AgentRoute StrEnum shared across agents
│   │   ├── streaming.py         extract_text_chunks() normalizer for AIMessageChunk
│   │   ├── context.py           Prompt-context builders (history, doc/image/profile)
│   │   ├── prompts/             System prompts (pure strings)
│   │   ├── teams/               One module per specialist team (each a sub-graph)
│   │   └── tools/               LangChain tools used by teams
│   └── templates/               HTML emails (verify_email.html, reset_password.html)
├── tests/                       Pytest unit & contract tests (security, router, agents, services)
├── Dockerfile                   python:3.11-slim, single uvicorn process
├── deploy.sh                    Build + restart container on EC2
├── requirements.txt
├── .env / .env.example
└── docs/                        ← you are here
```

#### 4.2.1 `app/` top level

| File | Responsibility |
|---|---|
| `main.py` | Builds the `FastAPI` app. Configures logging *before* other imports. `lifespan` sets env vars for OpenAI/LangSmith, opens the DB pool (running migrations), runs warm-up, and closes the pool on shutdown. Registers global exception handlers, middleware, and six routers. |
| `config.py` | `Settings(BaseSettings)` reads `.env`. Required: `secret_key`, `postgres_*`, `qdrant_url`, `openai_api_key`. Everything else has defaults. `get_settings()` is `lru_cache`d. Also exports `DEFAULT_MODEL`/`FAST_MODEL`. |

#### 4.2.2 `app/core/`

| File | Key symbols | Notes |
|---|---|---|
| `security.py` | `hash_password`, `verify_password`, `create_access_token`, `decode_access_token`, `create_refresh_token` | No FastAPI imports → safe to import anywhere. Access token = JWT (`sub`, `email`, `type="access"`, `exp`). Refresh token = `secrets.token_urlsafe(64)` stored in DB (opaque, revocable). `decode_access_token` rejects tokens whose `type != "access"`. |
| `dependencies.py` | `get_pool`, `get_current_user` | `get_current_user` validates the JWT and returns `{"id", "email"}` **without a DB lookup**. Uses `HTTPBearer`. |
| `logging.py` | `configure_logging`, `PraxisFormatter`, `set_request_id/get_request_id` | `ContextVar` request id is injected into every log line. Colour only if stdout is a TTY. Noisy libs forced to WARNING unless `LOG_LEVEL=DEBUG`. |
| `llm.py` | `get_chat_llm`, `get_fast_llm`, `get_structured_llm`, `clear_llm_caches` | Lazy `@lru_cache`-backed `ChatOpenAI` factories reading `Settings` on demand. Avoids import-time API key requirements and lets tests reset caches cleanly. |
| `http_client.py` | `get_http_client`, `close_http_client` | Shared, connection-pooled `httpx.AsyncClient` (max 50 connections / 20 keep-alive) closed gracefully during FastAPI lifespan shutdown. |

#### 4.2.3 `app/middleware/`

| File | Behaviour |
|---|---|
| `rate_limit.py` | Singleton `limiter = Limiter(key_func=_get_user_or_ip)`. Key is `user:<uuid>` if a valid Bearer JWT is present, else client IP. `rate_limit_handler` returns a friendly JSON 429. |
| `request_logging.py` | `RequestLoggingMiddleware(BaseHTTPMiddleware)`: reads or generates `X-Request-ID` (8 chars), sets the context var, logs `→ METHOD path` and `← METHOD path status (ms)`, echoes `X-Request-ID` in the response. Skips `/health`, `/metrics`, `/favicon.ico`. For SSE the timing is *time-to-first-byte*. |

#### 4.2.4 `app/routers/` (HTTP layer)

See [§6](#6-http-api-reference) for the endpoint table. Common pattern in every router:

```python
pool: asyncpg.Pool = Depends(get_pool)
current_user: dict = Depends(get_current_user)
owns = await verify_conversation_ownership(pool, conversation_id, current_user["id"])
if not owns: raise HTTPException(404, "Conversation not found.")
```

Ownership failures deliberately return **404, not 403**, to avoid leaking existence of other
users' conversations.

#### 4.2.5 `app/schemas/`

Pydantic v2 models, re-exported through `app/schemas/__init__.py`.

| Module | Models |
|---|---|
| `auth.py` | `RegisterRequest` (password ≥ 8), `LoginRequest`, `TokenResponse` (`needs_verification` flag), `RefreshRequest`, `LogoutRequest` (`logout_all_devices`), `UserMeResponse`, `VerifyEmailRequest`, `ForgotPasswordRequest`, `ResetPasswordRequest`, `UpdateProfileRequest` (age 1–120, string max 100) |
| `chat.py` | `ChatRequest` (`conversation_id`, `message`, `images[]` — base64 data-URIs or URLs), `MessageResponse` |
| `conversations.py`, `ingest.py`, `memory.py`, `health.py` | Small request/response models |

> **⚠ Gotcha:** `ChatRequest.images` says "max 5" in its description but the *schema doesn't
> enforce it*. The cap is applied later (`vision.py` slices `[:5]`, `storage.py` slices `[:5]`).
> There is also no request-size limit on base64 payloads.

#### 4.2.6 `app/services/`

| File | Purpose |
|---|---|
| `chat_stream.py` | **The SSE coordinator.** Uploads images to S3, iterates orchestrator events, detects client disconnects, buffers tokens, and — in `finally` — persists the assistant message under `asyncio.shield` and schedules background tasks. |
| `chat.py` | `auto_generate_title`: FAST_MODEL generates a 3–5 word title. |
| `ingestion.py` | Download (SSRF-safe) → parse → chunk → embed → upsert to Qdrant. |
| `memory.py` | Mem0 wrapper: `retrieve_memories`, `store_memories(_background)`, `delete_all_memories`. |
| `storage.py` | S3 upload/delete for chat images. |
| `email.py` | Verification and password-reset emails via Resend; falls back to logging a masked link if `RESEND_API_KEY` is unset. |
| `warmup.py` | Pre-loads FastEmbed BM25 and the Mem0 singleton at startup. |
| `vector_store.py` | Single source of truth for cached `QdrantClient`, `OpenAIEmbeddings`, `FastEmbedSparse`, and `QdrantVectorStore` singletons (`get_qdrant_client`, `get_vector_store`, etc.). |

#### 4.2.7 `app/db/`

One module per aggregate; all re-exported from `app/db/__init__.py` (so callers write
`from app.db import get_history`). See [§10](#10-data-layer).

#### 4.2.8 `app/agents/`

See [§8](#8-the-multi-agent-system) and [§9](#9-prompt-architecture).
Shared helper modules:
* `types.py` — defines `AgentRoute(StrEnum)` (`vision_agent`, `knowledge_team`, `research_team`, `follow_up`, `general`) as the single source of truth for route labels across router, orchestrator, and services.
* `streaming.py` — provides `extract_text_chunks()` to normalize both plain-string and multimodal content-block `AIMessageChunk` payloads into text tokens.

---

## 5. Startup, configuration, and lifecycle

### 5.1 Startup sequence (`app/main.py`)

```mermaid
sequenceDiagram
    participant P as Process start
    participant L as configure_logging()
    participant M as import app modules
    participant LS as lifespan startup
    participant DB as init_db_pool
    participant W as warmup_all_services

    P->>L: first thing, before other imports
    L-->>P: root handler, per-lib levels
    P->>M: routers, agents (compile LangGraph graphs at import)
    Note over M: ChatOpenAI clients + all StateGraphs are<br/>module-level singletons built at import time
    P->>LS: lifespan enter
    LS->>LS: export OPENAI_API_KEY / LANGCHAIN_* env vars
    LS->>DB: asyncpg.create_pool(min=2,max=10) + run_migrations
    LS->>W: gather(FastEmbed BM25, Mem0) in threads
    LS-->>P: yield → serving traffic
    Note over P: shutdown: pool.close()
```

**⚠ Gotcha — import-time side effects.** Importing `app.agents.orchestrator` instantiates
several `ChatOpenAI` clients and compiles every LangGraph graph. `ChatOpenAI` reads
`OPENAI_API_KEY` from the environment at construction; `main.py` only calls
`os.environ.setdefault(...)` *inside* lifespan. This works in practice because `.env` is
typically also exported in the environment (`--env-file .env` in `deploy.sh`), but a
deployment that relies solely on the `.env` file read by pydantic-settings could fail at
import time.

### 5.2 Configuration (`app/config.py`)

| Group | Variables |
|---|---|
| Server | `api_host`, `api_port`, `api_reload` (unused), `app_base_url`, `max_context_chars` (default 120 000; caps "global" RAG context) |
| Auth | `secret_key` (required), `algorithm=HS256`, `access_token_expire_minutes=30`, `refresh_token_expire_days=7` |
| Postgres | `postgres_user/password/host/port/db` |
| Qdrant | `qdrant_url`, `qdrant_api_key`, `qdrant_collection_name="collection"` |
| AI | `openai_api_key`, `llama_cloud_api_key`, `mem0_collection_name="praxis_memories"` |
| Web search | `firecrawl_api_key`, `tavily_api_key`, `exa_api_key` (each optional) |
| Email | `resend_api_key`, `resend_from_email`, `resend_from_name` |
| S3 | `aws_access_key_id`, `aws_secret_access_key`, `aws_s3_bucket`, `aws_s3_region="ap-south-1"` |
| LangSmith | `langchain_tracing_v2`, `langchain_api_key`, `langchain_project` |

Missing-optional-key behaviour is generally *graceful degradation*: no search keys → the web
tool returns a "not configured" message; no S3 bucket → image persistence is skipped; no
Resend key → email links are logged (masked); no LlamaParse key → scanned docs fail with a
descriptive error.

---

## 6. HTTP API reference

All paths are prefixed as shown. "Auth" = requires `Authorization: Bearer <access JWT>`.

### 6.1 Auth — `/api/v1/auth` (`app/routers/auth.py`)

| Method & path | Auth | Rate limit | Description |
|---|---|---|---|
| `POST /register` | – | 5/min | Creates the user (bcrypt in a thread), stores a one-time verification token, sends the email in a `BackgroundTask`. Returns `TokenResponse(access_token="", refresh_token="", needs_verification=True)` — **no usable tokens**. 409 if the email exists. |
| `POST /verify-email` | – | – | Consumes the token (`UPDATE … SET is_verified=TRUE, verification_token=NULL WHERE token=$1 AND is_verified=FALSE`). 400 if invalid/used. |
| `POST /login` | – | 10/min | 401 on bad credentials (same message for unknown email and wrong password), 403 if unverified, else issues access+refresh. |
| `POST /refresh` | – | – | Validates refresh token in DB, **rotates** (deletes old, issues new pair). |
| `POST /logout` | ✔ | – | Deletes one refresh token (scoped to user) or all with `logout_all_devices`. 204. |
| `GET /me` | ✔ | – | Profile + `memory_enabled`. |
| `PATCH /profile` | ✔ | – | Overwrites name/age/profession/city/state/country (empty strings → NULL). |
| `POST /forgot-password` | – | 5/min | Always returns the same 200 message (anti-enumeration). Token valid 30 min. |
| `POST /reset-password` | – | – | Validates unexpired token, bcrypt-hashes new password, clears token atomically. |

### 6.2 Conversations — `/api/v1/conversations` (`app/routers/conversations.py`)

| Method & path | Description |
|---|---|
| `GET ""` | List the user's conversations (`updated_at DESC`). **Side effect:** deletes empty, document-less conversations older than 1 h. |
| `POST ""` | Create a conversation (title default "New Conversation"). 201. |
| `GET /{id}/messages` | Last 50 messages; maps `metadata.image_urls` → `images`. |
| `GET /{id}/documents` | Distinct filenames ingested into the conversation. |
| `DELETE /{id}` | Purges Qdrant chunks, then S3 images (thread), then the Postgres row (CASCADE removes messages/docs). 204. |

### 6.3 Chat — `/api/v1/chat/stream` (`app/routers/chat.py`)

`POST` · Auth · **7/min per user**. Body: `{conversation_id, message, images[]}`. Reads optional
header `X-User-Timezone` (IANA name) for temporal grounding. Returns `text/event-stream`
with `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`.

SSE event vocabulary (`format_sse` in `chat_stream.py` → `event: <name>\ndata: <json>\n\n`):

| Event | Payload | Meaning |
|---|---|---|
| `agent_start` | `{agent, message}` | A team started, **or** a status update (teams reuse this event for progress text such as "Searching documents…"). |
| `token` | `{agent, content}` | Incremental answer text. |
| `done` | `{route}` | Terminal event; `route` = the executing team (last non-`ceo` agent seen). |
| `error` | `{message}` | Generic failure (details only in server logs). |

### 6.4 Ingestion — `/api/v1/ingest` (`app/routers/ingest.py`)

| Method & path | Description |
|---|---|
| `POST ""` | Body `{conversation_id, source_url}`. HTTP(S) only. Filename = last URL path segment. 409 on duplicate filename in the conversation. 422 for parse/validation errors, 500 otherwise. |
| `POST /file` | Multipart `file` + `conversation_id`. Extensions: `.pdf .docx .pptx .txt .md`; ≤ 20 MB. Written to a temp file, always deleted in `finally`. |

Both return `{message, documents_stored}` (= number of chunks).

### 6.5 Memory — `/api/v1/memory`

| Method & path | Description |
|---|---|
| `PATCH /toggle` | `{enabled: bool}` → sets `users.memory_enabled`. |
| `DELETE ""` | Deletes *all* Mem0 memories for the user (in a thread). |

### 6.6 Health — `GET /health`

Runs `SELECT 1` and Qdrant `get_collections()`. Returns `healthy` (200) or `degraded`
(**503**). Not authenticated; skipped by request logging. **⚠** A new `QdrantClient` is built
on every call.

---

## 7. End-to-end flows

### 7.1 A chat turn (the most important flow)

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as routers/chat.py
    participant DB as Postgres
    participant S as services/chat_stream.py
    participant O as agents/orchestrator.py
    participant M as Mem0/Qdrant
    participant G as LangGraph
    participant T as Team (general/knowledge/…)
    participant BG as Background tasks

    C->>R: POST /chat/stream (JWT, msg, images)
    R->>R: validate msg or images present
    R->>DB: verify_conversation_ownership
    R->>DB: gather(get_history(30), has_documents, memory_enabled, get_user_by_id)
    R->>DB: save_message(user)  (metadata.image_count)
    R-->>C: 200 StreamingResponse (SSE)
    R->>S: stream_chat_response(...)
    opt images present
        S->>S: upload_images_to_s3 (threads) → image_urls
        S->>DB: jsonb_set image_urls onto latest user message
    end
    S->>O: astream_graph_events(...)
    O->>M: retrieve_memories (thread) if memory_enabled
    O->>O: build SystemMessage = profile + memories + prior image summaries
    O->>G: astream(state, stream_mode="custom")
    G->>G: ceo_router_node → resolve_route
    G->>T: selected team node
    loop streaming
        T-->>G: writer({"event":"token", ...})
        G-->>O: custom event
        O-->>S: evt
        S->>S: request.is_disconnected()? break
        S-->>C: event: token / agent_start
    end
    O-->>S: {"event":"done","data":{"route":…}}
    S-->>C: event: done
    Note over S: finally: asyncio.shield(save_message(assistant, metadata))
    S->>BG: store_memories_background (if memory on AND no documents)
    S->>BG: auto_generate_title (if title == "New Conversation")
```

Key behaviours to remember:

* **History is read *before* the new user message is saved**, and the query is passed
  separately, so the user's message is not duplicated in the prompt.
* Partial answers are persisted even if the client disconnects or the stream errors
  (`finally` block + `asyncio.shield`). If the shielded write was cancelled the code re-raises
  `CancelledError` at the very end.
* **Memory extraction is skipped when the conversation has documents** — intentionally, so
  document facts don't leak into a user's global memory.
* Titles are generated only if the stream didn't error.

### 7.2 Routing decision (CEO)

```mermaid
flowchart TD
    A["resolve_route(query, history, flags)"] --> B{"has_images?"}
    B -- yes --> V["vision_agent"]
    B -- no --> C{"trivial greeting regex?"}
    C -- yes --> F["follow_up"]
    C -- no --> D{"has history AND rewrite-verb regex?"}
    D -- yes --> F
    D -- no --> E{"explicit research regex?"}
    E -- yes --> RT["research_team"]
    E -- no --> L["LLM structured output → RouteDecision"]
    L -->|exception| G["general"]
    V --> H["_apply_hard_gates"]
    F --> H
    RT --> H
    L --> H
    G --> H
    H -->|"knowledge_team w/o documents  OR  vision_agent w/o images"| G2["general"]
    H -->|otherwise| OUT["final route"]
```

The **hard gate is Python code**, not prompt text, so prompt injection can't route to
`knowledge_team` without documents (see `_ASSET_GATES` in `app/agents/router.py`).

### 7.3 Knowledge team (CRAG)

```mermaid
flowchart LR
    S([START]) --> RW["rewrite\n(decontextualise vs history)"]
    RW --> RT["retrieve\n(expand to 3 queries,\nparallel hybrid search,\nmerge + dedupe)"]
    RT --> EV["evaluate\n(structured LLM:\nsufficient?)"]
    EV -- sufficient --> SY["synthesize\n(stream answer)"]
    EV -- insufficient --> WF["web_fallback\n(web_search_tool)"]
    WF --> SY
    SY --> E([END])
```

* `rewrite_query` is a **no-op when there is no history**.
* `_expand_queries` asks `FAST_MODEL` for two variants and returns `[original, v1, v2]`
  (so **3 retrievals per document question** when expansion succeeds; 1 if it fails).
* `retrieve_node` runs the three retrievals concurrently (`asyncio.gather`); each retrieval
  is a synchronous Qdrant call pushed to a thread.
* `evaluate_doc_context` only sees the first 4000 chars of merged context and **fails open**
  (`True`) on any exception; empty/<50-char context → `False`.
* The `collect_context` flag lets the sub-graph stop before `synthesize` and return the raw
  context (declared but not currently used by the orchestrator).

**⚠ Gotcha — `_rrf_merge` is not Reciprocal Rank Fusion.** Despite its name/docstring it
splits each result string on blank lines and concatenates unique chunks in
first-seen order (query order × result order). There is no rank-based scoring. Each
*individual* hybrid search is fused by Qdrant (dense + sparse); the *cross-query* merge is a
simple dedupe-concat. Rename it or implement true RRF.

### 7.4 Retrieval modes (`app/agents/tools/retriever.py`)

`build_hybrid_retriever(user_id, conversation_id)` returns a LangChain `StructuredTool`
named `knowledge_base_search`.

| Mode | Trigger | Behaviour |
|---|---|---|
| **Global** | Query contains any keyword in `_GLOBAL_INTENT_KEYWORDS` ("summarize", "overview", "key points", "introduction", …) | Scrolls **all** chunks for the conversation (100/page), sorts by page, concatenates up to `max_context_chars`, appends a ceiling note if truncated. |
| **Specific** | Otherwise | Hybrid (dense+BM25) top-**10** with a user+conversation filter. |

Tenant isolation filter (`should` of two `must`s) accepts both payload layouts —
`user_id`/`conversation_id` at top level **and** under `metadata.*` — because older points
and LangChain's own layout differ. If Qdrant is unreachable at build time, the tool returns
an "unavailable" string instead of raising.

### 7.5 Research team

```mermaid
flowchart LR
    S([START]) --> P["planner\n(3-step numbered plan)"]
    P --> R["researcher\n(create_agent with arxiv/pubmed/wikipedia/web)"]
    R --> D{"iteration < min(len(plan),3)?"}
    D -- yes --> R
    D -- no --> RP["reporter\n(stream structured Markdown report)"]
    RP --> E([END])
```

* One plan step per loop; `findings` accumulate via the `operator.add` reducer.
* A fresh `create_agent(...)` is built **on each iteration**; `recursion_limit=4` bounds
  tool-call loops. Per-step tool failures degrade to a stub finding rather than failing.
* `MAX_RESEARCH_ITERATIONS = 3` is tuned against proxy/keep-alive timeouts (Dockerfile sets
  `--timeout-keep-alive 300`).
* The reporter's tokens are streamed via LangGraph `stream_mode="messages"`; if none were
  streamed, the final report from the `updates` event is emitted as one chunk.

### 7.6 General agent

A sub-graph over `MessagesState`: `call_model → (tools_condition) → tools → call_model …`.
Uses `llm.bind_tools([web_search_tool])` + prebuilt `ToolNode` (native function-calling).
Streaming filters out `ToolMessage`s and tool-call chunks so only user-visible text reaches
SSE. Current time (in the user's timezone if `X-User-Timezone` is valid) is injected as a
leading `SystemMessage`.

### 7.7 Vision agent

* The orchestrator node pre-fetches document context *if the conversation has documents*:
  retriever on the user query, falling back to `"summarize document"`.
* Builds one multimodal `HumanMessage` with text + up to 5 `image_url` blocks
  (raw base64 gets a `data:image/png;base64,` prefix; `data:`/`http` pass through).
* Prior-turn image knowledge comes from **text summaries** stored in message metadata
  (first paragraph ≤200 chars of the vision answer), not by re-sending old images.

**⚠ Gotcha:** `image_urls` (S3) are stored and returned to the client for display, and are
placed in `OrchestratorState`, but **no node currently re-loads old images** into the model.
Follow-up questions about an earlier image rely solely on the 200-char summary.

### 7.8 Document ingestion

```mermaid
flowchart TD
    U["POST /ingest or /ingest/file"] --> O["verify ownership"]
    O --> D["check_document_exists (case-insensitive filename, per conversation)"]
    D -->|dup| X409["409"]
    D --> SRC{"remote URL?"}
    SRC -- yes --> DL["download_file:\nSSRF check → stream ≤50MB → manual redirects ≤3,\nre-validate each hop, reject text/html"]
    SRC -- file --> TMP["temp file (≤20MB)"]
    DL --> P
    TMP --> P["parse_document (thread)"]
    P --> L1{"local extract ≥ 50 chars?\n(PyMuPDF / python-docx / txt / md)"}
    L1 -- yes --> CH
    L1 -- no --> LP["LlamaParse fast_mode (markdown)"]
    LP -->|ok| CH
    LP -->|fail but partial local text| CH
    LP -->|nothing at all| ERR["ValueError → 422"]
    CH["chunk: RecursiveCharacterTextSplitter\n800 chars / 100 overlap"] --> EM["embed: OpenAI 3-small (dense) + FastEmbed BM25 (sparse)"]
    EM --> Q["QdrantVectorStore.from_documents (HYBRID)"]
    Q --> FIN["mark has_documents=TRUE; insert conversation_documents row"]
```

Chunk payload metadata: `{source: filename, page: n, user_id, conversation_id}`.
All CPU/IO-heavy steps (`parse_document`, `chunk_texts`, `store_documents`) run via
`asyncio.to_thread`.

**⚠ Gotchas**

* Ingestion happens **synchronously inside the HTTP request** (no queue). Large documents
  tie up the request for the whole parse+embed duration.
* The "page" for `.txt/.md/.docx` is always `1` (the whole text is one "page").
* `.pptx` has no local extractor → always needs LlamaParse.
* The URL-ingest endpoint takes the *filename* from the URL; query strings are stripped.
* If Qdrant upsert succeeds but the Postgres insert then fails, vectors are orphaned until
  the conversation is deleted.

### 7.9 Long-term memory

* **Read:** every turn (if `memory_enabled`), `retrieve_memories(user_id, query, limit=5)`
  → bullet list injected as a leading `SystemMessage` ("What you remember about this
  user…"). Runs in `asyncio.to_thread`. Errors → empty string (never blocks the chat).
* **Write:** after the answer is persisted, `store_memories_background` hands
  `"User: …\nAssistant: …"` to `mem0.add(..., user_id=…)` in a thread. Mem0 uses
  `FAST_MODEL` to extract facts and `text-embedding-3-small` to embed; stored in the Qdrant
  collection `praxis_memories`.
* **Controls:** `PATCH /memory/toggle`, `DELETE /memory`.
* The retrieve path tolerates both Mem0 search signatures (`filters={"user_id":…}` first,
  then `user_id=…`).

### 7.10 Auth lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant A as /auth
    participant DB as Postgres
    participant E as Resend

    C->>A: POST /register
    A->>DB: INSERT user (bcrypt), set verification_token
    A-->>E: BackgroundTask send_verification_email
    A-->>C: 201 {needs_verification:true, tokens:""}
    C->>A: POST /verify-email {token}
    A->>DB: is_verified=TRUE, token=NULL (single use)
    C->>A: POST /login
    A->>DB: lookup, bcrypt verify, check is_verified
    A->>DB: INSERT refresh_token (opaque, 7d)
    A-->>C: {access JWT 30m, refresh}
    loop every request
        C->>A: Authorization: Bearer <access>
        Note over A: decode JWT only — no DB hit
    end
    C->>A: POST /refresh {refresh}
    A->>DB: lookup (unexpired) → delete old → insert new
    A-->>C: new pair
```

---

## 8. The multi-agent system

### 8.1 Top-level graph (`app/agents/orchestrator.py`)

```mermaid
flowchart TD
    S([START]) --> CEO["ceo_router"]
    CEO -->|knowledge_team| K["knowledge_team"]
    CEO -->|research_team| RS["research_team"]
    CEO -->|general| GN["general"]
    CEO -->|vision_agent| V["vision_agent"]
    CEO -->|follow_up| FU["follow_up"]
    K --> E([END])
    RS --> E
    GN --> E
    V --> E
    FU --> E
```

**State (`OrchestratorState`, a `TypedDict`):** `messages`, `query`, `user_id`,
`conversation_id`, `has_documents`, `images`, `image_urls`, `user_tz`, `route`,
`final_answer`, `image_history`.

**Streaming mechanism.** Nodes don't return tokens; they call
`get_stream_writer()` and emit dicts shaped `{"event": ..., "data": ...}`.
`astream_graph_events` runs the graph with `stream_mode="custom"` and yields those dicts
verbatim, then appends the `done` event. Each team exposes an `async` generator
(`astream_*`) that the node loops over and re-emits through the writer. The `route` reported
in `done` is the last `agent_start.agent` that wasn't `"ceo"`.

**Context assembly (`astream_graph_events`)**

1. `history` dicts → `HumanMessage`/`AIMessage` (note: `system` rows from DB become `AIMessage`).
2. `_extract_image_summaries_from_history` → last 5 summaries (or a placeholder like
   "User uploaded N image(s) in a previous turn").
3. Memories (thread) + profile (`build_user_profile_context`: name, age, profession, location).
4. All three joined into a single leading `SystemMessage` inserted at index 0.

**History window sizes (they differ by consumer):**

| Consumer | Window |
|---|---|
| DB fetch for chat | last 30 messages |
| CEO router prompt | last 20 messages, each truncated to 500 chars |
| Follow-up node | last 10 messages |
| Vision agent | last 10 messages |
| Knowledge/Research `format_history` | last 8 messages × 500 chars (default) |
| General agent | **entire** loaded history (30) |

### 8.2 Teams summary

| Module | Graph shape | Model(s) | Tools |
|---|---|---|---|
| `teams/general.py` | `call_model ⇄ tools` loop | DEFAULT (temp 0.2) | `web_search_tool` |
| `teams/knowledge.py` | rewrite → retrieve → evaluate → (web_fallback) → synthesize | DEFAULT + FAST (expansion) | `build_hybrid_retriever`, `web_search_tool` |
| `teams/research.py` | planner → researcher↺ → reporter | DEFAULT (temp 0) | arXiv, PubMed, Wikipedia, web |
| `teams/vision.py` | generate | DEFAULT (temp 0.2) | – |
| `orchestrator.follow_up_node` | direct stream | DEFAULT (temp 0.7) | – |

### 8.3 Web search subgraph (`tools/web_search.py`)

`router → search → synthesize`, exposed as one `StructuredTool` named `web_search`.

1. **Router**: builds the set of configured providers from env keys.
   0 providers → `none`; 1 → use it; else heuristics first
   (time-sensitive regex → Firecrawl; "paper/benchmark/architecture…" regex → Exa), then a
   `FAST_MODEL` one-word classification, defaulting to Tavily.
2. **Search**: tries the chosen provider then *all other configured providers* in order;
   first non-empty result wins. Each provider first tries the official LangChain partner
   package and falls back to a raw `httpx` call.
3. **Synthesize**: dedupe by URL, top 5, formatted as numbered Markdown links with ≤800-char
   snippets under a `### Web Search Results (<Provider>)` heading.
   Missing keys or zero results produce explanatory strings (never exceptions).

### 8.4 Other tools

| Tool | Notes |
|---|---|
| `arxiv_search` | `ArxivQueryRun`, top-3, 1500 chars each. |
| `pubmed_search` | NCBI `esearch` (3 ids) + `esummary`; returns title/PMID/date/first 3 authors. No abstracts. Errors returned as strings. |
| `wikipedia_search` | MediaWiki `list=search`, top-3 snippets, HTML highlight spans stripped. |
| `get_current_time_str` | Formats now in the user's tz (falls back to server local time). |
| `knowledge_base_search` | See [§7.4](#74-retrieval-modes-appagentstoolsretrieverpy). |

All tools **return error strings instead of raising**, so a flaky provider degrades the
answer rather than killing the stream.

---

## 9. Prompt architecture

Prompts are plain strings in `app/agents/prompts/`, one module per team. Dynamic data is
injected by the *calling code*, not templated inside prompt modules (except `.format()` on
the research/knowledge "HUMAN" templates).

| Prompt | File | Role & key rules |
|---|---|---|
| `ROUTER_SYSTEM` | `prompts/orchestrator.py` | "Chief Routing Officer". Priority list: vision → knowledge (only with docs) → research (only on explicit request) → follow_up → general (default). Bias: `follow_up > general > knowledge > research`. Outputs `primary_route` via structured output. |
| `FOLLOW_UP_SYSTEM` | same | Persona for direct replies; "perform the task immediately without fluff". |
| `GENERAL_SYSTEM` | `prompts/general.py` | Praxis persona. Conditional personalisation (don't invent traits). **Mandates calling `web_search` first** for sports/news/prices/dates/etc. LaTeX for math, Markdown formatting. |
| `QUERY_REWRITER_SYSTEM` | `prompts/knowledge.py` | Resolve pronouns; output only the query. |
| `EVALUATOR_SYSTEM` | same | JSON `{sufficient, reason}`; `false` if chunks lack info or the query asks for real-time web facts. |
| `SYNTHESIZER_SYSTEM/HUMAN` | same | Document primacy, citation mandate (`[Source: file]`), zero-hallucination, adapt to user profile. Human template has `{query}`, `{rag_results}`, `{web_results}`. |
| `PLANNER_SYSTEM` | `prompts/research.py` | Exactly 3 non-overlapping steps; maps domains to tools; numbered list only. |
| `RESEARCHER_HUMAN` | same | "Select and invoke the SINGLE best tool"; 3–5 dense sentences. |
| `REPORTER_SYSTEM/HUMAN` | same | Fixed Markdown report skeleton (Executive Summary, Analysis, Implications, Limitations, Key Takeaways). |
| `VISION_SYSTEM` | `prompts/vision.py` | OCR/diagram/code transcription, compare multiple images, cross-reference docs, build on earlier analyses. |
| Web-search `ROUTER_PROMPT` | inline in `tools/web_search.py` | One-word provider choice. |

**Prompt-context builders** (`app/agents/context.py`):

* `format_history(history, last_n, max_chars_per_msg)` — accepts dicts *or* `BaseMessage`s,
  flattens multimodal content lists to text, truncates with `…`.
* `build_doc_context(has_documents)` — tells the CEO to route to knowledge **only** if the
  question concerns the uploaded files.
* `build_image_context(has_images, count, has_documents)` — nudges to `vision_agent`.
* `build_user_profile_context(user_row)` — name/age/profession/location bullets.

**Defence-in-depth against routing mistakes:** regex fast-paths (cheap, deterministic) →
LLM (structured output, so no free text) → Python hard gates → crash fallback to `general`.

**Observability:** most functions carry `@traceable(...)` for LangSmith (enabled only when
`LANGCHAIN_TRACING_V2=true` and a key is set).

---

## 10. Data layer

### 10.1 PostgreSQL schema

Created idempotently on every startup by `run_migrations` (list `MIGRATION_STATEMENTS`
in `app/db/migrations/schema.py`). There is **no migration-version table**; every statement
uses `IF NOT EXISTS`.

```mermaid
erDiagram
    users ||--o{ conversations : owns
    users ||--o{ refresh_tokens : has
    conversations ||--o{ messages : contains
    conversations ||--o{ conversation_documents : has

    users {
        uuid id PK
        varchar email UK
        text hashed_password
        timestamp created_at
        bool is_verified
        text verification_token
        text password_reset_token
        timestamp password_reset_expires_at
        varchar full_name
        bool memory_enabled
        int age
        varchar profession
        varchar city
        varchar state
        varchar country
    }
    conversations {
        uuid id PK
        uuid user_id FK
        varchar title
        timestamp created_at
        timestamp updated_at
        bool has_documents
    }
    messages {
        uuid id PK
        uuid conversation_id FK
        varchar role "user|assistant|system"
        text content
        timestamp created_at
        jsonb metadata
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        text token UK
        timestamp expires_at
        timestamp created_at
    }
    conversation_documents {
        uuid id PK
        uuid conversation_id FK
        varchar filename
        timestamp created_at
    }
```

**Indexes:** `conversations(user_id)`, `messages(conversation_id, created_at ASC)`,
`conversation_documents(conversation_id)`, `refresh_tokens(user_id)`,
GIN on `messages(metadata)`.

**Message `metadata` JSONB keys in use**

| Key | Written on | Meaning |
|---|---|---|
| `image_count` | user message | number of images sent |
| `image_urls` | user message (S3 upload) and assistant message (vision route) | persisted S3 URLs; surfaced as `images` in the history API |
| `image_summaries` | assistant message (vision route) | `[first paragraph ≤200 chars]` used as cross-turn context |

### 10.2 Query catalogue (`app/db/`)

| Module | Functions (all take `pool` first) |
|---|---|
| `connection.py` | `init_db_pool(settings)` – pool `min_size=2, max_size=10`, then runs migrations on one connection |
| `users.py` | `create_user`, `get_user_by_email`, `get_user_by_id`, `set_verification_token`, `verify_email_token`, `set_password_reset_token`, `get_user_by_reset_token`, `reset_user_password`, `update_user_profile`, `get/set_memory_enabled` |
| `conversations.py` | `create_conversation`, `get_conversations_by_user` (+ prune), `delete_conversation`, `verify_conversation_ownership`, `get/mark_conversation_has_documents`, `get/update_conversation_title` |
| `messages.py` | `get_history` (CTE: newest N → re-sorted ascending), `save_message` (transaction: insert + bump `conversations.updated_at`) |
| `documents.py` | `check_document_exists`, `add_conversation_document`, `get_conversation_documents`, `delete_conversation_qdrant_chunks` |
| `refresh_tokens.py` | `save/get/delete_refresh_token`, `delete_all_user_refresh_tokens` |

Patterns:

* Always parameterised (`$1…`) — no string-built SQL → no SQL injection surface.
* "Did it work?" checks on `UPDATE/DELETE` compare the status string (`== "UPDATE 1"`).
* Timestamps are naive UTC (`TIMESTAMP`, not `TIMESTAMPTZ`); expiry comparisons use
  `NOW() AT TIME ZONE 'utc'`, and Python code strips `tzinfo` before inserting.
* `has_documents` is a **sticky flag** ("has ever had a document") — it is never reset, and
  there is **no API to delete an individual document**.
* Conversation prune: `DELETE … WHERE has_documents=FALSE AND created_at < now()-1h AND NOT EXISTS (messages)`
  runs on every list call; the 1 h grace avoids racing a just-opened tab.

### 10.3 Qdrant

Two logical uses of the same cluster:

| Collection | Owner | Contents |
|---|---|---|
| `settings.qdrant_collection_name` (default `collection`) | LangChain `QdrantVectorStore` | One point per chunk. Named vectors `dense` (OpenAI 3-small) and `sparse` (BM25). Payload: `page_content` + `metadata{source,page,user_id,conversation_id}`. |
| `settings.mem0_collection_name` (default `praxis_memories`) | Mem0 | User memories; auto-created by Mem0. |

Isolation is **by payload filter, not by collection** — every read must apply the
`user_id` + `conversation_id` filter (the retriever does; keep it that way).
Deleting a conversation issues a filter-delete for both payload layouts.

### 10.4 S3

Key layout `chat-images/{conversation_id}/{uuid4hex}.{ext}`; URLs are plain virtual-hosted
`https://{bucket}.s3.{region}.amazonaws.com/{key}` (so the bucket/objects must be publicly
readable or fronted by something that makes them so). Upload runs in threads (max 5
images). Conversation deletion lists and batch-deletes the prefix.

---

## 11. Authentication, authorization & security

| Concern | Implementation |
|---|---|
| Passwords | bcrypt with per-hash salt; hashing/verification run in `asyncio.to_thread` |
| Access token | HS256 JWT, 30 min, claims `sub`, `email`, `type=access`, `exp` |
| Refresh token | Opaque 64-byte URL-safe string in DB, 7 days, **rotated on every use**, revocable (single or all devices) |
| Email verification | Required before login (403 otherwise). Legacy users auto-verified by migration. Single-use token. |
| Password reset | 30-min single-use token, anti-enumeration response, bcrypt re-hash |
| Authorization | Resource-ownership checks (`verify_conversation_ownership`) on every conversation-scoped route; 404 on mismatch |
| Rate limits | register 5/min · login 10/min · forgot-password 5/min · chat 7/min — keyed by user UUID else IP |
| SSRF defence | `_validate_safe_url`: http(s) only; resolves DNS and rejects private/loopback/link-local/multicast/reserved and `169.254.169.254`; **re-validates every redirect hop** (manual redirects, max 3); rejects HTML content; caps 50 MB |
| Upload limits | extension allow-list, 20 MB |
| Error hygiene | Global handlers return generic messages; raw errors only in logs; `HTTPException` details containing "Traceback"/"Error code:" are sanitised |
| Multi-tenancy | Postgres by `user_id`/`conversation_id`; Qdrant by payload filter |
| Secrets in logs | Email links are masked when logged (`abcd...wxyz`) |

### 11.1 Authorization matrix

| Resource | Rule |
|---|---|
| Conversation (read/write/delete/chat/ingest/docs) | `conversations.user_id == current_user.id` else 404 |
| Refresh-token logout | Deletes only tokens matching `(token, user_id)` |
| Memory endpoints | Always operate on `current_user.id` |
| `/health`, `/auth/register|login|refresh|verify-email|forgot|reset` | Public |

**⚠ Security-relevant gotchas**

1. **CORS is `allow_origins=["*"]`** with `allow_methods/headers=["*"]`. Since auth is via
   Bearer header (not cookies) this isn't a CSRF hole, but restrict it to the real frontend
   origin(s) in production.
2. **JWT trust without DB check.** `get_current_user` never touches the DB, so a deleted or
   un-verified user keeps access until the 30-min token expires.
3. **No refresh-token reuse detection.** Rotation deletes the old token, but a replayed old
   token simply fails — a stolen-and-used token isn't treated as a compromise signal and
   doesn't invalidate the family.
4. **Rate-limit storage is in-memory per process** (slowapi default). With multiple
   uvicorn workers/containers each has its own counters. Use a Redis backend for real limits.
5. **`/auth/refresh`, `/auth/verify-email`, `/auth/reset-password`, and both ingest routes
   have no explicit rate limit.** (`/ingest` triggers paid embedding/parsing calls.)
6. **Reset/verification tokens are stored in plaintext** in the DB (compare with refresh
   tokens, also plaintext). Hashing them would limit blast radius on a DB leak.
7. **No resend-verification endpoint** (the email service comment says "future feature").
8. **Image/base64 payload size is unbounded** at the API layer.
9. **`SECRET_KEY` has no minimum-strength check.**
10. **S3 URLs are public-style**; any holder of a URL can read the image.

---

## 12. Middleware, logging, error handling

### 12.1 Middleware order

`app.add_middleware` stacks in LIFO order, so the effective inbound order is:

```
CORSMiddleware  →  RequestLoggingMiddleware  →  SlowAPIMiddleware  →  route
```

(CORS was added last, so it is outermost.)

### 12.2 Logging

* Format: `YYYY-MM-DD HH:MM:SS LEVEL [request_id] logger.name: message`.
* Request id: `X-Request-ID` header if sent, else 8 hex chars. Set in a `ContextVar`, so it is
  visible in all logs *within the same asyncio task context*. **⚠** Background tasks created
  with `asyncio.create_task` copy the context at creation time (so they keep the id), but
  work in threads started via `to_thread` also inherit the context — good.
* Log prefixes follow a `[component]` convention: `[startup]`, `[Router]`, `[KnowledgeTeam]`,
  `[WebSearch]`, `[ingestion]`, `[memory]`, `[Chat Stream]`, `[email]`, `[Storage]`, `[qdrant]`.

### 12.3 Error-handling strategy

| Layer | Strategy |
|---|---|
| Global | `Exception` → 500 with a fixed friendly message; `StarletteHTTPException` → pass-through with sanitised detail; `RateLimitExceeded` → friendly 429 JSON |
| Routers | Raise `HTTPException` with specific codes (400/401/403/404/409/413/422/500) |
| SSE stream | Exceptions inside the generator can't change the HTTP status (headers already sent) → emit `event: error` and still persist the partial answer |
| Tools | Catch and *return* error strings so the agent can continue |
| Optional integrations (S3, Mem0, Qdrant cleanup, email, title) | Log and continue; never break the primary action |
| LLM-dependent decisions | Defined fail-safe: router → `general`; evaluator → `sufficient=True`; query rewrite/expansion → original query |

### 12.4 Validation

Pydantic models at the edge (email format via `EmailStr`, password ≥ 8, field lengths,
age bounds). Manual validation for upload type/size, URL scheme/host, duplicate filenames,
and "message or image required" on chat.

### 12.5 State management

* **No server-side session state.** Graphs are compiled once at import and are re-entrant;
  all per-request data is in the state dict passed to `astream`.
* Module-level singletons: LLM clients, compiled graphs, the slowapi limiter, the S3 client
  (lazy), the Mem0 instance (`lru_cache`), `_background_tasks` set.
* Durable state = Postgres (users, convos, messages, tokens, doc registry) + Qdrant
  (vectors, memories) + S3 (images).

---

## 13. Background work & concurrency model

There is **no job queue, scheduler, cron, or webhook receiver**. "Background" means:

| Mechanism | Used for | Where |
|---|---|---|
| FastAPI `BackgroundTasks` | verification & password-reset emails (sync Resend calls → run in threadpool) | `routers/auth.py` |
| `asyncio.create_task` with a strong-ref set | memory extraction, auto-title | `services/chat_stream.py` (`_track_background_task`) |
| `asyncio.to_thread` | bcrypt, Mem0 read/write, Qdrant sync client, S3 boto3, parsing/chunking/embedding, FastEmbed warm-up | throughout |
| `asyncio.gather` | 4 parallel DB reads in chat; parallel multi-query retrieval; parallel S3 uploads; parallel warm-ups | `routers/chat.py`, `teams/knowledge.py`, `services/storage.py`, `services/warmup.py` |
| `asyncio.shield` | persisting the assistant message / reading title during client disconnect | `services/chat_stream.py` |

The event loop stays responsive because **all blocking SDK calls are offloaded to threads**.
When adding a new blocking call, follow that rule.

**⚠ Operational implications**

* Background tasks live in the *process*. A container restart (e.g. `deploy.sh`) loses any
  in-flight memory-extraction/title tasks.
* The default thread pool is shared by everything above; heavy ingestion can starve chat
  turns' Mem0/Qdrant calls under load.
* Dockerfile runs a **single uvicorn process** (no `--workers`), so CPU-bound work competes
  with the event loop's thread pool within one process.

---

## 14. External services & integrations

| Service | Used for | Failure behaviour |
|---|---|---|
| **OpenAI** | chat models, embeddings, Mem0 LLM/embedder | Router → `general`; stream emits `error`; ingest returns 500 |
| **Qdrant** | chunk store + Mem0 store | Retriever returns "unavailable" string; `/health` degraded (503); cleanup errors logged only |
| **PostgreSQL** | everything relational | Startup fails fast; runtime errors → 500 |
| **Firecrawl / Tavily / Exa** | `web_search` | Ordered provider fallback → friendly message |
| **arXiv / PubMed / Wikipedia** | research tools | Error strings returned to agent |
| **LlamaParse** | fallback parsing for scans/PPTX | Falls back to partial local text, else 422 |
| **AWS S3** | image persistence | Optional; skipped when unconfigured or on error |
| **Resend** | emails | Logged, never breaks registration |
| **LangSmith** | tracing | Enabled via env only |

Notable dependency characteristics (`requirements.txt`): almost everything is pinned with
`>=` (no upper bounds, no lockfile) — builds are not reproducible, and the fast-moving
LangChain/LangGraph/Mem0 family can break between builds. Consider pinning/locking.

---

## 15. Conventions & patterns

1. **Layering:** router → service/agent → db. No SQL outside `app/db`.
2. **`app/db/__init__.py` is a façade:** import from `app.db`, not the submodules.
3. **Singletons at module scope** for LLMs and compiled graphs; **factory per request** for
   the retriever (needs user/conversation filter).
4. **Team module contract:** each team exposes an `async` generator:
   * General / Vision → yield `str` tokens.
   * Knowledge / Research → yield dicts `{"type": "status"|"token", ...}`.
   The orchestrator node adapts these into SSE custom events.
5. **Streaming dual-mode:** teams stream via LangGraph `stream_mode=["messages","updates"]`
   and filter by `metadata["langgraph_node"]`; the `updates` branch is a fallback that emits
   the full answer if no token chunks arrived.
6. **Content blocks:** every stream consumer handles both `str` and `list[{"type":"text",…}]`
   chunk content (OpenAI Responses-style models can return blocks).
7. **Defensive LLM calls:** structured output + explicit fallbacks, never trust free text.
8. **Naming:** log prefix `[component]`; `_private` for module internals; `astream_*` for
   async generators; `*_node` for graph nodes.
9. **Comments carry rationale** (the "why": race windows, security reasoning); preserve them.
10. **IDs are UUID strings**; DB rows converted with `str(...)` at boundaries.

### 15.1 Assumptions baked into the code

* A conversation is the unit of document scope and isolation (docs don't cross
  conversations, by design).
* English-only Wikipedia and regex heuristics (greeting/follow-up/research patterns).
* Model IDs in `config.py` exist on the configured OpenAI account.
* One uvicorn process / one container behind a reverse proxy that honours
  `X-Accel-Buffering: no` and long keep-alives.
* The web client sends `X-User-Timezone`.

---

## 16. Known gotchas, inconsistencies & tech debt

Ranked roughly by impact.

| # | Area | Issue | Suggested fix |
|---|---|---|---|
| 1 | RAG | `_rrf_merge` isn't RRF (dedupe-concat); the three queries' ranking info is discarded. | Implement real RRF over `(doc_id, rank)` lists, or have the retriever return structured results. |
| 2 | RAG | ~~Global-query detection runs query expansion 3× unnecessarily.~~ *(Partially resolved: `knowledge.py` now checks `is_global_query()` before running multi-query expansion; intent classification can still be refined.)* | Classify intent once with a lightweight classifier if heuristic false positives appear. |
| 3 | Ingestion | Synchronous, in-request, no progress/queue; orphaned vectors on partial failure; `.pptx` requires LlamaParse; page numbers meaningless for DOCX/TXT. | Background job + status endpoint; compensating delete; real pagination. |
| 4 | Vision | Old images are never re-sent; only 200-char summaries. | Re-load `image_urls` for follow-ups that reference them. |
| 5 | Security | ~~Wildcard CORS~~ *(Resolved: configurable `cors_origins_list` in `Settings`)*; in-memory rate limits; plaintext one-time tokens; JWT never re-checked against DB; no limit on ingest/refresh routes. | See §11 list (Redis-backed limiter & token hashing deferred). |
| 6 | Reliability | Background tasks are process-local and lost on restart; single worker. | Queue (e.g. Celery/ARQ/SQS) for memory/title/ingest. |
| 7 | Startup | ~~LLM clients constructed at import time (before lifespan sets env).~~ **Resolved** via lazy `@lru_cache` factories in `app/core/llm.py`. | — |
| 8 | Data | No migration versioning; `has_documents` is sticky; no per-document delete; naive timestamps. | Adopt Alembic; derive `has_documents` from `conversation_documents`; `TIMESTAMPTZ`. |
| 9 | API | Chat history endpoint caps at 50 with no pagination; `/auth/register` docstring says it returns tokens but returns empty ones; app `version="1.0.0"` while the module docstring says `v1.1.0-prod`; `api_reload` setting unused. | Cleanup. |
| 10 | Agents | A new `create_agent` per research iteration; `collect_context` path unused; `image_urls` in state unused; `system` DB rows mapped to `AIMessage`. | Cleanup / document. |
| 11 | Health | ~~`QdrantClient` created per probe.~~ **Resolved** via shared `get_qdrant_client()` singleton in `app/services/vector_store.py`. | — |
| 12 | Research | PubMed returns metadata only (no abstracts); Wikipedia English-only snippets (not full articles). | Fetch abstracts / extracts. |
| 13 | Tests | ~~**No automated tests exist in the repo.**~~ **Resolved** — pytest suite added under `tests/` covering router, security, SSRF, clients, services, DB, and agents. | Expand integration/E2E coverage over time. |
| 14 | Hard-coded limits | e.g. `7/minute` chat, `k=10`, 800/100 chunking, 3 research steps, 5 images, 4000-char evaluator window — scattered across modules. | Move to `Settings`. |
| 15 | Auto-prune side effect | ~~A `GET` that deletes rows (`get_conversations_by_user`).~~ **Resolved** — `prune_empty_conversations()` separated from conversation reads in `app/db/conversations.py`. | — |

---

## 17. How to extend the system

### 17.1 Add a new endpoint

1. Add Pydantic models in `app/schemas/<area>.py` and re-export in `app/schemas/__init__.py`.
2. Add SQL helpers in `app/db/<area>.py`; re-export in `app/db/__init__.py`.
3. Create/extend a router in `app/routers/`; use `Depends(get_pool)` and
   `Depends(get_current_user)`; enforce ownership; add `@limiter.limit("…")` (and a
   `request: Request` parameter — slowapi requires it).
4. `app.include_router(...)` in `app/main.py` for a new router file.

### 17.2 Add a DB column/table

Append an idempotent SQL string (`ALTER TABLE … ADD COLUMN IF NOT EXISTS …`) to
`MIGRATION_STATEMENTS` in `app/db/migrations/schema.py` (order matters). It runs on next boot.

### 17.3 Add a new agent team

Following the docstring in `_build_orchestrator_graph`:

1. Create `app/agents/prompts/<team>.py` and `app/agents/teams/<team>.py` exposing
   `astream_<team>(...)` (an async generator) built on its own `StateGraph`.
2. In `orchestrator.py`: write a `<team>_node` that loops over the generator and emits
   `writer({"event": "agent_start"|"token", "data": {...}})`; `builder.add_node(...)`;
   add the label to the `RouteLabel` `Literal` in `router.py`, to the conditional-edge map,
   to the `for node_name in [...]` edge-to-END loop, and to `ROUTER_SYSTEM`.
3. If it needs an asset (like documents), add it to `_ASSET_GATES`.
4. Add fast-path regexes only if the intent is unambiguous.

### 17.4 Add a new tool

Create a `StructuredTool.from_function(coroutine=..., name=..., description=...)` in
`app/agents/tools/`, export it in `tools/__init__.py`, and bind it in the team
(`bind_tools([...])` / `create_agent(tools=[...])`). Return strings on failure; never block
the loop (use `httpx.AsyncClient` or `asyncio.to_thread`).

### 17.5 Add a new web-search provider

Write `_search_<name>()` returning `list[SearchResultItem]`, register it in `provider_funcs`
and the key-detection block in `router_node`, add a config key, and mention it in
`ROUTER_PROMPT`.

### 17.6 Add a new file type to ingestion

Add the extension to `ALLOWED_EXTENSIONS` (router) and a local extractor branch in
`_try_fast_local_extract` (or rely on LlamaParse).

---

## 18. Running, deploying, debugging

### 18.1 Local

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # fill required values
python -m app.main                                     # uvicorn w/ reload on :8000
# or: uvicorn app.main:app --reload
```

Required env: `SECRET_KEY`, `POSTGRES_*`, `QDRANT_URL`, `OPENAI_API_KEY`. Swagger UI at
`/docs` (use "Authorize" with a Bearer access token).

Useful debugging switches: `LOG_LEVEL=DEBUG`, `NO_COLOR=1`, `LANGCHAIN_TRACING_V2=true` +
`LANGCHAIN_API_KEY` (LangSmith traces of every router/team node).

### 18.2 Production (as scripted)

* `Dockerfile`: `python:3.11-slim`, installs `build-essential libpq-dev`, runs
  `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --timeout-keep-alive 300`.
* `deploy.sh` (on the EC2 host): `docker build` → stop/remove old container → `docker run -d
  --restart unless-stopped -p 8000:8000 --env-file .env` → prune images → verify the container
  is `running` → tail logs. **This is a stop-then-start deploy → brief downtime and in-flight
  SSE streams are cut.**
* Health probe for load balancers: `GET /health` (503 when degraded).

### 18.3 Debugging cheat-sheet

| Symptom | Where to look |
|---|---|
| Wrong team answered | `[Router] '<query>' -> <route>` log; fast-path regexes in `router.py`; hard gates |
| "Knowledge base retrieval is unavailable" | Qdrant URL/key; collection must exist (created on first ingest) |
| RAG returns nothing | payload layout/filter (`user_id`+`conversation_id`), `has_documents` flag, ingestion log counts |
| Web answers stale | `web_search` provider keys; `[WebSearch] Selected …` log; GENERAL_SYSTEM mandate |
| No streaming in prod | proxy buffering (needs `X-Accel-Buffering: no` honoured), keep-alive timeout |
| Memory not recalled | `memory_enabled`, conversation has documents (extraction skipped), Mem0 logs `[memory]` |
| Emails missing | `RESEND_API_KEY`; otherwise the masked link is in logs |
| 429s | per-user key; limits in §11 |
| Follow-up about an image is vague | only a 200-char summary persists (§7.7) |

---

## 19. Glossary

| Term | Meaning |
|---|---|
| **CEO router** | The routing node/logic that picks which team answers (`agents/router.py`). |
| **Team** | A specialist LangGraph sub-graph (`agents/teams/*`). |
| **CRAG** | Corrective RAG — evaluate retrieved context and fall back to web search if insufficient. |
| **Hybrid search** | Dense (semantic) + sparse (BM25 keyword) retrieval in one Qdrant query. |
| **Global query** | A "summarize/overview" style question answered from *all* chunks rather than top-k. |
| **Custom stream mode** | LangGraph mode where nodes push arbitrary events via `get_stream_writer()`. |
| **SSE** | Server-Sent Events; the one-way streaming protocol used for chat. |
| **Mem0** | Library that extracts and retrieves long-term "memories" about a user. |
| **Hard gate** | A Python-enforced precondition on a route (docs for knowledge, images for vision). |
| **Refresh-token rotation** | Each refresh deletes the old token and issues a new one. |

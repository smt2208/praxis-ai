# Praxis Backend — Comprehensive Technical & Interview Guide

> **What is Praxis?** A production-grade multi-agent AI backend. It features an intelligent "CEO Router" that classifies incoming user intent and dispatches queries to specialist AI teams (General Web Search, Corrective RAG over documents, Deep Research, Multimodal Vision, and Direct Follow-up). Responses stream in real-time to the client using Server-Sent Events (SSE).
>
> **Core Tech Stack:** FastAPI • PostgreSQL (raw SQL via `asyncpg`, zero ORM) • Qdrant (hybrid dense/sparse vector DB) • LangGraph (declarative state machine orchestration) • OpenAI GPT-4o / GPT-4o-mini • Mem0 (long-term episodic memory) • AWS S3 (multimodal asset storage) • Resend (transactional email) • Docker

---

## 30-Second Interview Elevator Pitch

> *"Praxis is a high-performance, stateless multi-agent chat backend built with FastAPI, PostgreSQL, and LangGraph. Instead of a monolithic LLM prompt, we employ an intent-driven routing architecture: a 4-tier CEO Router dispatches requests across 5 specialist teams, including Corrective RAG with hybrid search in Qdrant, a multi-step research team querying academic databases, and a multimodal vision agent. Responses stream over Server-Sent Events with active client-disconnect detection to prevent wasted compute. On the infrastructure side, we use a dual-token JWT and opaque refresh token architecture, asyncpg connection pooling with zero ORM overhead, and coroutine-safe context tracking for distributed observability."*

---

## Part 1 — Authentication & Security Architecture

### The Dual-Token Strategy

We use two distinct types of tokens, each tailored to its security and performance profile:

| Token | Type | Lifetime | Stored Where | Verification Mechanism | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Access Token** | Signed JWT (`HS256`) | 30 minutes | Client only (memory / secure store) | Cryptographic signature math (zero database queries) | Sent on every API request in `Authorization: Bearer <token>` |
| **Refresh Token** | Cryptographic opaque string (`secrets.token_urlsafe(64)`) | 7 days | PostgreSQL `refresh_tokens` table | Database lookup & expiry check | Sent only to `/api/v1/auth/refresh` to rotate tokens |

#### Interview Answer: "Why JWT for access, but opaque for refresh?"
> *"We use JWTs for access tokens because they are cryptographically self-contained. The payload stores the user ID, email, and expiration timestamp signed with our secret key. Our authentication dependency verifies the token in memory in sub-millisecond time without touching PostgreSQL. Since chat requests stream hundreds of SSE events, avoiding a DB lookup on every single API hit protects database throughput.*  
> *Conversely, we use opaque random tokens stored in PostgreSQL for refresh tokens because we need **instant revocation**. If a user logs out, changes their password, or suspects account compromise, we delete the database record immediately, instantly killing the session without needing a complex distributed blocklist."*

---

### JWT Payload Structure & Claims

```json
{
  "sub": "550e8400-e29b-41d4-a716-446655440000",
  "email": "user@example.com",
  "type": "access",
  "exp": 1728648000
}
```

* **`sub` (Subject):** The user's immutable UUID.
* **`email`:** Included for quick logging and context injection without DB round-trips.
* **`type`: `"access"`:** Crucial security guard against **type-confusion attacks**. If an attacker attempts to pass a refresh token to a protected endpoint, `decode_access_token()` rejects it immediately.
* **`exp`:** Unix expiration timestamp, verified automatically by `jose.jwt.decode`.

---

### Registration Flow (Step-by-Step)

```
Frontend                          FastAPI Backend (POST /api/v1/auth/register)
   |                                               |
   |-- { email, password, full_name } ------------>|
   |                                               |-- 1. Check duplicate email:
   |                                               |      SELECT id FROM users WHERE email = $1
   |                                               |      -> 409 Conflict if found
   |                                               |
   |                                               |-- 2. Hash password with bcrypt:
   |                                               |      asyncio.to_thread(hash_password, plain)
   |                                               |      (Offloaded to thread pool so CPU-heavy
   |                                               |       12-round hashing never blocks event loop)
   |                                               |
   |                                               |-- 3. INSERT user into 'users' table:
   |                                               |      UUID PK, is_verified = FALSE
   |                                               |
   |                                               |-- 4. Generate one-time verification token:
   |                                               |      token = secrets.token_urlsafe(32)
   |                                               |      UPDATE users SET verification_token = $1
   |                                               |
   |                                               |-- 5. Dispatch transactional email:
   |                                               |      FastAPI BackgroundTasks queues Resend call
   |                                               |      (Non-blocking; client receives 201 immediately)
   |                                               |
   |<-- 201 Created { needs_verification: true } --|
```

#### Why `asyncio.to_thread` for password hashing?
Bcrypt deliberately runs multiple CPU-intensive rounds (~100–200ms of pure computation). If executed synchronously in an `async def` route, it freezes Python's single-threaded event loop, blocking all concurrent I/O operations for every active user. Using `asyncio.to_thread(hash_password, ...)` offloads the blocking computation to Python's internal worker thread pool.

---

### Email Verification Flow (Granular Mechanics)

```
User clicks link in email --> Frontend extracts token --> POST /api/v1/auth/verify-email
                                                                  |
                                                                  |-- Atomic SQL Execution:
                                                                  |   UPDATE users
                                                                  |   SET is_verified = TRUE,
                                                                  |       verification_token = NULL
                                                                  |   WHERE verification_token = $1
                                                                  |     AND is_verified = FALSE
                                                                  |
                                                                  |-- Check affected rows:
                                                                  |   result == "UPDATE 1" -> 200 OK
                                                                  |   result == "UPDATE 0" -> 400 Bad Request
```

* **One-Time Consumption:** In the exact same SQL statement that sets `is_verified = TRUE`, `verification_token` is set to `NULL`.
* **Replay Attack Immunity:** If a verification link is clicked twice, or intercepted after use, `WHERE verification_token = $1` matches zero rows, returning an immediate `400 Bad Request: "Verification link is invalid or has already been used."`
* **Local Development Resilience:** If `RESEND_API_KEY` is omitted, the service gracefully logs the verification URL to the console instead of crashing, allowing full offline local development.

---

### Login & Authentication Flow

```
Frontend                          FastAPI Backend (POST /api/v1/auth/login)
   |                                               |
   |-- { email, password } ----------------------->|
   |                                               |-- 1. Rate limit check: 10/minute per IP (SlowAPI)
   |                                               |
   |                                               |-- 2. Fetch user:
   |                                               |      SELECT * FROM users WHERE email = $1
   |                                               |      -> If not found: 401 Unauthorized
   |                                               |
   |                                               |-- 3. Verify password:
   |                                               |      asyncio.to_thread(verify_password, ...)
   |                                               |      -> If invalid: 401 Unauthorized
   |                                               |      (Identical generic error prevents user enumeration)
   |                                               |
   |                                               |-- 4. Check account status:
   |                                               |      if not user["is_verified"]:
   |                                               |          raise 403 "Please verify your email"
   |                                               |
   |                                               |-- 5. Issue dual tokens:
   |                                               |      access_token = create_access_token(user_id, email)
   |                                               |      refresh_token = secrets.token_urlsafe(64)
   |                                               |      INSERT INTO refresh_tokens (user_id, token, expires_at)
   |                                               |
   |<-- 200 OK { access_token, refresh_token } ----|
```

---

### Refresh Token Rotation Strategy

To eliminate persistent session hijacking, Praxis enforces strict **single-use token rotation**:

```
Frontend (Access token expired)             Backend (POST /api/v1/auth/refresh)
   |                                                        |
   |-- { refresh_token } ---------------------------------->|
   |                                                        |-- 1. Look up in PostgreSQL:
   |                                                        |      SELECT * FROM refresh_tokens
   |                                                        |      WHERE token = $1
   |                                                        |        AND expires_at > (NOW() AT TIME ZONE 'utc')
   |                                                        |      -> 401 if missing or expired
   |                                                        |
   |                                                        |-- 2. Immediately delete old token:
   |                                                        |      DELETE FROM refresh_tokens WHERE token = $1
   |                                                        |      (Old token is now dead forever)
   |                                                        |
   |                                                        |-- 3. Mint fresh pair:
   |                                                        |      new_access = create_access_token(...)
   |                                                        |      new_refresh = create_refresh_token(...)
   |                                                        |      INSERT INTO refresh_tokens (...)
   |                                                        |
   |<-- 200 OK { new_access_token, new_refresh_token } -----|
```

* **Stolen Token Containment:** A stolen refresh token can only be used once. As soon as the legitimate client performs its automated background refresh, the old token is deleted. If an attacker consumed it first, the legitimate user's refresh fails, immediately alerting the system/user to re-authenticate.

---

### Request Authentication: Zero-Database Cryptographic Verification

```python
# app/core/dependencies.py -> get_current_user()

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> dict:
    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")

    user_id: str = payload.get("sub")
    email: str = payload.get("email")
    if not user_id or not email:
        raise HTTPException(status_code=401, detail="Invalid token payload.")

    return {"id": user_id, "email": email}
```

* **Zero DB Overhead:** Verification is pure cryptographic math (`HS256` HMAC-SHA256 signature check + expiration check).
* **Tamper Proof:** Modifying a single character of the payload or user ID invalidates the signature, causing `decode_access_token` to raise `JWTError`.

---

### Session Invalidation & Password Reset

| Endpoint | Behavior | Security Rationale |
| :--- | :--- | :--- |
| `POST /api/v1/auth/logout` | If `logout_all_devices=False`: `DELETE FROM refresh_tokens WHERE token = $1 AND user_id = $2`.<br/>If `logout_all_devices=True`: `DELETE FROM refresh_tokens WHERE user_id = $1`. | Instantly invalidates current or all active device sessions in a single index-backed SQL query. |
| `POST /api/v1/auth/forgot-password` | Always returns `200 OK` with `"If an account exists for this email, a password reset link has been sent."` | **Anti-User Enumeration:** Attackers cannot test which emails are registered by probing response status codes or response times. |
| `POST /api/v1/auth/reset-password` | Atomic query updates `hashed_password` and clears `password_reset_token = NULL`, `password_reset_expires_at = NULL` `WHERE password_reset_expires_at > NOW()`. | Atomic consumption prevents replay attacks. Links expire strictly after 30 minutes. |

---

### Security Architecture Matrix

| Vector | Defense Mechanism | Implementation Details |
| :--- | :--- | :--- |
| **Password Cracking** | Adaptive salted hashing | Bcrypt with 12 rounds, offloaded to worker thread pool |
| **Token Forgery** | Cryptographic signatures | HS256 JWT with private `SECRET_KEY` |
| **Session Hijacking** | Token rotation + instant revoking | Opaque refresh tokens stored in DB; single-use rotation |
| **Brute Force Attacks** | IP-level Rate Limiting | `slowapi`: 5/min on register & forgot-password, 10/min on login |
| **User Enumeration** | Timing & response normalization | Identical 401 error on login; constant 200 OK on forgot-password |
| **Type Confusion** | JWT claim gating | Rejects tokens where `payload.type != "access"` |
| **Distributed Tracing** | Context-safe correlation ID | `X-Request-ID` attached to all logs via Python `ContextVar` |

---

## Part 2 — Core Chat Workflow & Multi-Agent Routing

### The Life of a Message: High-Level Pipeline

All conversations route through a unified, high-performance streaming endpoint: `POST /api/v1/chat/stream`.

```
User sends message / image
           |
           v
 [1] Chat Router (app/routers/chat.py)
     ├── Authenticate via JWT (0 ms DB time)
     ├── Verify conversation ownership (404 anti-enumeration)
     ├── Parallel pre-flight DB queries (asyncio.gather)
     └── Save incoming user message to Postgres
           |
           v
 [2] Stream Service (app/services/chat_stream.py)
     ├── Upload images to S3 (if present)
     └── Open Starlette StreamingResponse (text/event-stream)
           |
           v
 [3] Orchestrator (app/agents/orchestrator.py)
     ├── Build context (history, image summaries, Mem0 long-term facts, profile)
     └── Execute LangGraph StateGraph (stream_mode="custom")
           |
           v
 [4] CEO Router (app/agents/router.py)
     ├── Tier 1: Fast-path regex (0 ms)
     ├── Tier 2: Structured output LLM (RouteDecision)
     ├── Tier 3: Python hard gates (document & image validation)
     └── Tier 4: Crash-proof fallback -> 'general'
           |
           v
 [5] Specialist Team Execution
     ├── General Agent: Multi-engine web search subgraph
     ├── Knowledge Team: CRAG with hybrid Qdrant search
     ├── Research Team: Multi-step academic & web planner
     ├── Vision Agent: Multimodal GPT-4o with doc context
     └── Follow-Up Node: Direct low-latency LLM response
           |
           v
 [6] Real-Time SSE Token Delivery
     └── Polling request.is_disconnected() to stop early on client exit
           |
           v
 [7] Post-Stream Lifecycle (Finally Block)
     ├── asyncio.shield(save_message) -> guaranteed DB write
     ├── Background Mem0 memory extraction (if documents absent)
     └── Async auto-titling for new conversations
```

---

### Step 1 — Parallel Pre-Flight Queries in the Router

To achieve sub-second Time-To-First-Token (TTFT), `chat.py` avoids sequential database round-trips by running four essential lookups concurrently using `asyncio.gather()`:

```python
history, has_documents, mem_enabled, user_profile = await asyncio.gather(
    get_history(pool, body.conversation_id, limit=30),
    get_conversation_has_documents(pool, body.conversation_id),
    get_memory_enabled(pool, current_user["id"]),
    get_user_by_id(pool, current_user["id"]),
)
```

1. **`history`:** Last 30 messages fetched via an optimized composite-index CTE.
2. **`has_documents`:** Fast boolean check verifying whether documents are attached to this conversation.
3. **`mem_enabled`:** User-level toggle for Mem0 long-term memory.
4. **`user_profile`:** Demographic data (profession, city, state) injected into the system prompt for tailored responses.

*Total latency is bounded by the slowest single query (~20ms) instead of the sum of all four (~80ms).*

---

### The Optimized History Query (Interview Favorite)

```sql
-- app/db/messages.py -> get_history()

WITH recent_messages AS (
    SELECT role, content, metadata, created_at
    FROM messages
    WHERE conversation_id = $1
    ORDER BY created_at DESC
    LIMIT $2
)
SELECT * FROM recent_messages
ORDER BY created_at ASC;
```

#### Why `DESC LIMIT 30` then `ASC`?
* A naive query with `ORDER BY created_at ASC LIMIT 30` returns the **oldest** 30 messages in the thread, completely missing recent context.
* Writing `ORDER BY created_at ASC` over a large thread without `LIMIT` requires PostgreSQL to perform an expensive table scan.
* The CTE query leverages the composite index `CREATE INDEX idx_messages_conversation_id_created ON messages (conversation_id, created_at ASC)`. PostgreSQL walks the index backwards to instantly pluck the latest 30 rows in single-digit milliseconds, then the outer query sorts those 30 rows chronologically for the LLM.

---

### Step 2 — SSE Stream Service & Client Disconnect Detection

`app/services/chat_stream.py` handles the W3C Server-Sent Events protocol. Crucially, it actively listens for client disconnects during token streaming:

```python
async for evt in astream_graph_events(...):
    # Check if user closed tab or aborted request
    if await request.is_disconnected():
        logger.info("[Chat Stream] Client disconnected prematurely: conv_id=%s", conversation_id)
        break

    event_type = evt.get("event", "message")
    data = evt.get("data", {})

    if event_type == "token":
        content = data.get("content", "")
        if content:
            full_answer.append(content)

    yield format_sse(event_type, data)
```

#### Why this matters:
If a user closes their browser tab or navigates away mid-generation, standard streaming implementations continue invoking the LLM until the answer completes. By calling `await request.is_disconnected()` on every yielded event, Praxis breaks the loop immediately, preventing wasted OpenAI API costs and freeing backend worker resources.

#### Bulletproof Persistence: `asyncio.shield`
```python
finally:
    final_text = "".join(full_answer)
    if final_text:
        try:
            await asyncio.shield(
                save_message(pool, conversation_id, "assistant", final_text, metadata=assistant_metadata)
            )
        except asyncio.CancelledError:
            saved_cancelled = True
```
When a client aborts the HTTP connection, FastAPI cancels the streaming coroutine. Without `asyncio.shield()`, the database save operation would be cancelled mid-flight, losing the generated answer. Wrapping `save_message()` in `asyncio.shield()` ensures the write completes reliably in the background.

#### Preventing Premature Garbage Collection (`RUF006`):
Background coroutines (such as memory extraction and titling) are wrapped via `_track_background_task()`, which maintains strong references in a module-level `set[asyncio.Task]` with discard callbacks. This prevents Python's garbage collector from destroying active tasks before completion.

---

### Step 3 — The 4-Tier CEO Router (`app/agents/router.py`)

Routing is the core architectural differentiator in Praxis. Rather than burning LLM tokens on every trivial greeting, we use a 4-tier decision pipeline:

```
                      User Query
                          |
                          v
      +---------------------------------------+
      | Tier 1: Fast-Path Regex (0 ms)        |
      | - Images present?  -> vision_agent   |
      | - "hi", "thanks"   -> follow_up       |
      | - "summarize this" -> follow_up       |
      | - "research..."    -> research_team   |
      +---------------------------------------+
                          | (No match)
                          v
      +---------------------------------------+
      | Tier 2: Structured Output LLM         |
      | ChatOpenAI with structured output     |
      | Pydantic schema: RouteDecision        |
      +---------------------------------------+
                          |
                          v
      +---------------------------------------+
      | Tier 3: Python Hard Gates             |
      | Gated: knowledge_team needs has_docs  |
      | Gated: vision_agent needs has_images  |
      | Missing assets? Redirect to 'general' |
      +---------------------------------------+
                          | (Exception catch)
                          v
      +---------------------------------------+
      | Tier 4: Crash-Proof Fallback          |
      | Any routing error -> 'general'        |
      +---------------------------------------+
```

#### Why Python Hard Gates?
Prompt injection can easily trick an LLM router into returning `{"primary_route": "knowledge_team"}` when no documents are uploaded. Our Python layer enforces:
```python
_ASSET_GATES = {
    "knowledge_team": "has_documents",
    "vision_agent": "has_images",
}
```
If the asset flag is false, Python deterministically overrides the LLM's decision and routes to `"general"`. Code-level enforcement is 100% immune to prompt hacking.

---

### Step 4 — The 5 Specialist Agent Teams

```mermaid
graph TD
    START --> CEO[CEO Router]
    CEO -->|general| G[General Agent: Web Search]
    CEO -->|knowledge_team| K[Knowledge Team: CRAG]
    CEO -->|research_team| R[Research Team: Multi-Step]
    CEO -->|vision_agent| V[Vision Agent: Multimodal]
    CEO -->|follow_up| F[Follow-Up: Direct LLM]

    G --> END
    K --> END
    R --> END
    V --> END
    F --> END
```

| Specialist Team | Trigger Condition | Core Mechanism | Primary Tools |
| :--- | :--- | :--- | :--- |
| **General Agent** | Default route (~80% of queries) | ReAct agent for live data, coding, and general tasks | Cascading multi-engine web search (Firecrawl, Exa, Tavily) |
| **Knowledge Team** | Document questions when `has_documents = True` | **Corrective RAG (CRAG)**: query rewriting, parallel expansion, hybrid search, retrieval grading | Qdrant Hybrid Search (Dense 1536d + FastEmbed BM25 sparse) |
| **Research Team** | In-depth research queries ("research...", "deep dive") | Multi-step autonomous planning: Planner → Researcher loop → Reporter | ArXiv API, PubMed API, Wikipedia API, Web Search |
| **Vision Agent** | Image(s) attached to query | Multimodal analysis with cross-turn summary memory & doc grounding | GPT-4o Vision, S3 storage, Qdrant doc retriever |
| **Follow-Up Node** | Trivial greetings, confirmations, rephrasings | Direct context-aware generation with zero tool overhead | Standalone LLM prompt |

---

### Corrective RAG (CRAG) in the Knowledge Team

Praxis implements a battle-tested CRAG pattern to eliminate hallucinations:

1. **Query Rewriting:** Rewrites conversational context into a self-contained search query (e.g., *"what about its side effects?"* → *"side effects and adverse reactions of [Drug X]"*).
2. **Parallel Expansion:** Generates 3 query variants to maximize vector recall across multiple phrasings.
3. **Qdrant Hybrid Retrieval:** Computes dense vector similarity (`text-embedding-3-small`, 1536 dimensions) alongside sparse BM25 keyword weights (`FastEmbed`).
4. **Retrieval Quality Grading:** An evaluator node grades retrieved chunks as `"sufficient"` or `"insufficient"`.
5. **Correction Loop:** If chunks are deemed insufficient, the agent triggers a web search fallback rather than guessing or hallucinating an answer.

---

### Multimodal Vision Agent & Cross-Turn Continuity

When a user attaches images:
1. Images are uploaded to AWS S3, and their URLs are stored in message metadata.
2. The vision agent analyzes the image alongside the user's query and optional document context.
3. **Cross-Turn Continuity:** When the vision agent finishes, an image summary is extracted and stored in `messages.metadata['image_summaries']`.
4. In subsequent conversation turns (even text-only turns like *"what did the graph say about Q3?"*), `_extract_image_summaries_from_history()` scans recent history and injects prior image context into the system prompt, preserving visual context across turns.

---

## Part 3 — Memory, Ingestion & Infrastructure

### Dual-Layer Memory Architecture

Praxis balances immediate dialogue flow with long-term personalization through a decoupled memory system:

```
                         Memory Architecture
                                  |
         +------------------------+------------------------+
         |                                                 |
         v                                                 v
  Short-Term Context                              Long-Term Memory
  - Last 30 messages                              - Mem0 Episodic Memory
  - Fast PostgreSQL CTE lookup                    - Qdrant Vector Store
  - Ephemeral per-conversation                    - Cross-conversation facts
```

#### Why suppress long-term memory extraction during document RAG?
In `app/services/chat_stream.py`:
```python
if memory_enabled and not has_documents:
    _track_background_task(store_memories_background(user_id, query, final_text))
```
When a user uploads a proprietary PDF (e.g., an NDA or company financial report), extracting facts into global Mem0 memory would cause private document facts to leak into unrelated future chat threads. Suppressing memory extraction when `has_documents = True` prevents cross-conversation data contamination.

---

### Document Ingestion & Hybrid Search Flow

```
POST /api/v1/ingest/file (multipart) or POST /api/v1/ingest (URL)
                       |
                       |-- 1. Extract Text: PyMuPDF (.pdf), python-docx (.docx), Firecrawl (web)
                       |-- 2. Chunking: 500-token chunks with 50-token overlap
                       |-- 3. Dual Vector Embeddings:
                       |      - Dense: OpenAI text-embedding-3-small (1536 dims)
                       |      - Sparse: FastEmbed BM25 (keyword frequency weights)
                       |-- 4. Upsert to Qdrant collection scoped by conversation_id
                       |-- 5. Mark conversation: UPDATE conversations SET has_documents = TRUE
```

---

### Database Schema (PostgreSQL via `asyncpg`)

```sql
users
├── id (UUID PK, DEFAULT gen_random_uuid())
├── email (VARCHAR(255) UNIQUE NOT NULL)
├── hashed_password (TEXT NOT NULL)
├── full_name (VARCHAR(100))
├── is_verified (BOOLEAN NOT NULL DEFAULT FALSE)
├── verification_token (TEXT)
├── password_reset_token (TEXT)
├── password_reset_expires_at (TIMESTAMP)
├── memory_enabled (BOOLEAN NOT NULL DEFAULT TRUE)
├── age, profession, city, state, country (User Profile Context)
└── created_at (TIMESTAMP)

conversations
├── id (UUID PK, DEFAULT gen_random_uuid())
├── user_id (UUID REFERENCES users(id) ON DELETE CASCADE)
├── title (VARCHAR(255) DEFAULT 'New Conversation')
├── has_documents (BOOLEAN NOT NULL DEFAULT FALSE)
└── created_at, updated_at (TIMESTAMP)

messages
├── id (UUID PK, DEFAULT gen_random_uuid())
├── conversation_id (UUID REFERENCES conversations(id) ON DELETE CASCADE)
├── role (VARCHAR(50) CHECK (role IN ('user', 'assistant', 'system')))
├── content (TEXT NOT NULL)
├── metadata (JSONB DEFAULT '{}'::jsonb)  -- image_urls, image_summaries, route
└── created_at (TIMESTAMP)

refresh_tokens
├── id (UUID PK, DEFAULT gen_random_uuid())
├── user_id (UUID REFERENCES users(id) ON DELETE CASCADE)
├── token (TEXT UNIQUE NOT NULL)
├── expires_at (TIMESTAMP NOT NULL)
└── created_at (TIMESTAMP)

conversation_documents
├── id (UUID PK, DEFAULT gen_random_uuid())
├── conversation_id (UUID REFERENCES conversations(id) ON DELETE CASCADE)
├── filename (VARCHAR(255) NOT NULL)
└── created_at (TIMESTAMP)
```

#### Performance Indexes:
1. `idx_conversations_user_id`: Fast conversation listing and user ownership verification.
2. `idx_messages_conversation_id_created`: Composite index (`conversation_id, created_at ASC`) powering the CTE history queries.
3. `idx_conv_docs_conversation_id`: Fast lookup for document presence.
4. `idx_refresh_tokens_user_id`: Fast revocation of all user tokens on logout.
5. `idx_messages_metadata`: GIN index for JSONB metadata queries.

---

### Stateless Server Architecture

> **Praxis is completely stateless.** The backend application servers store zero conversational state in local memory. Every incoming request:
> 1. Cryptographically validates the user's JWT in memory.
> 2. Loads the last 30 messages from PostgreSQL.
> 3. Pulls episodic memories from Qdrant via Mem0 and demographic data from PostgreSQL.
> 4. Assembles the LangGraph StateGraph, executes the specialist nodes, and streams tokens.
> 5. Writes the final message back to PostgreSQL.
>
> **Production Benefits:**
> * Horizontal scalability: Spin up 20 replicas behind an AWS ALB or Nginx with zero sticky session configuration.
> * Zero downtime deployments: Rolling restarts never drop active user conversations.
> * Fault isolation: If a container crashes, another immediately picks up the next turn without state loss.

---

## Part 4 — Top Interview Questions & How to Ace Them

### Q1: "Why use raw SQL with asyncpg instead of SQLAlchemy or an ORM?"
**Answer:**
> *"We chose raw SQL via `asyncpg` for three reasons: performance, transparency, and explicit control over async I/O.*  
> *First, `asyncpg` is the fastest PostgreSQL driver for Python, operating natively over the async binary protocol without the abstraction layer overhead of ORMs. Second, in a multi-agent system where history lookups happen on every single user prompt, having explicit control over our CTE queries and index walking (like our `DESC LIMIT 30` then `ASC` composite query) is critical. Third, ORM features like lazy loading are notorious for accidentally triggering hidden synchronous queries inside async event loops, leading to hard-to-detect performance degradation. In Praxis, every query is explicit, measurable, and easily optimized using `EXPLAIN ANALYZE`."*

---

### Q2: "How does Praxis handle client disconnects during token streaming?"
**Answer:**
> *"When streaming AI tokens over Server-Sent Events, users often close the browser or cancel the request before generation finishes. In `app/services/chat_stream.py`, we poll `await request.is_disconnected()` inside the token consumption loop. If the client drops the TCP connection, we break the loop immediately, preventing wasted OpenAI token generation fees.*  
> *To prevent data loss, the cleanup logic is wrapped in an `asyncio.shield()` block inside the `finally` clause. When FastAPI cancels the coroutine, `asyncio.shield` protects the `save_message()` operation, guaranteeing that whatever partial or complete response was generated gets safely committed to PostgreSQL."*

---

### Q3: "What prevents prompt injection from forcing the router into restricted tools?"
**Answer:**
> *"We use a defense-in-depth architecture combining structured outputs with deterministic Python hard gates.*  
> *First, the CEO router does not output free-form text; it returns a strict Pydantic schema validated by LangChain's structured output mechanism. Second, even if an adversarial user crafts a prompt that fools the LLM into selecting `knowledge_team` when no documents exist, our routing engine executes code-level hard gates (`_apply_hard_gates`). This function checks our asset dictionary: if `has_documents` is `False`, Python deterministically overrides the route to `general`. A prompt injection attack cannot alter Python code execution."*

---

### Q4: "How do you avoid freezing the FastAPI event loop with synchronous tasks?"
**Answer:**
> *"FastAPI runs on a single-threaded asynchronous event loop. Calling synchronous, blocking operations directly in an `async def` route halts the entire server for all concurrent users. We strictly categorize operations:*
> * *Pure async I/O (database queries via `asyncpg`, streaming HTTP requests via `httpx`) runs natively on the event loop.*
> * *CPU-bound operations (Bcrypt password hashing with 12 rounds) and synchronous third-party SDK calls (AWS S3 uploads with `boto3`, Mem0 search calls) are explicitly wrapped in `asyncio.to_thread()`, delegating them to worker threads without starving the main event loop."*

---

### Q5: "How does your Refresh Token Rotation work, and what happens during a replay?"
**Answer:**
> *"When a user logs in, we issue a 30-minute JWT access token and generate a 64-byte high-entropy opaque refresh token (`secrets.token_urlsafe(64)`) persisted in PostgreSQL. When the access token expires, the client calls `/api/v1/auth/refresh`.*  
> *The backend looks up the token and immediately deletes it (`DELETE FROM refresh_tokens WHERE token = $1`) before issuing a brand-new access and refresh token pair. Because deletion is immediate, a refresh token can only ever be used once. If an attacker steals a token and uses it, the legitimate user's subsequent refresh attempt fails with `401 Unauthorized`, immediately alerting the user to re-authenticate and revoking the compromised session."*

---

### Q6: "Why do you use SSE instead of WebSockets for the chat interface?"
**Answer:**
> *"WebSockets provide full-duplex communication, which is necessary for multiplayer games or bidirectional audio streaming. However, for an AI chat application, user messages are discrete HTTP requests, and the LLM response is a unidirectional stream of tokens from server to client.*  
> *SSE operates natively over standard HTTP/2, requires no special upgrade handshakes, works seamlessly through corporate proxies and firewalls without custom port configuration, and includes built-in browser reconnection logic via `EventSource`. It is simpler, more resilient, and perfectly matched to LLM token streaming."*

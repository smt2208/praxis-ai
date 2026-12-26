# Praxis backend guide

Praxis runs as one FastAPI application. The central model can answer directly or combine tools across multiple rounds before returning one JSON answer. The application loads conversation state from PostgreSQL for each request.

Start with [the HTTP contract](../README.md#chat-request-and-response), then follow [the chat service](../app/services/chat.py) and [the orchestrator](../app/agents/orchestrator.py). See the [project structure](../README.md#-project-structure) for the full directory map.

## Architecture

```mermaid
flowchart TD
    HTTP[FastAPI routers] --> Dependencies[Authentication and ownership]
    HTTP --> Services[Application services]
    HTTP --> Schemas[Request and response models]
    Services --> DB[PostgreSQL queries]
    Services --> Graph[Orchestrator]
    Services --> Clients[Integrations]
    Graph <-->|Requests and evidence| Tools[Scoped tools and workflows]
    Tools --> Clients
    Clients --> External[Mem0, S3, Resend, Qdrant and search providers]
```

| Directory | Responsibility | Example |
|---|---|---|
| `routers/` | HTTP validation, dependencies, status codes and error responses | `dependencies.require_conversation_owner` |
| `schemas/` | Wire contracts and field validation | `chat.ChatRequest` |
| `services/` | Operations spanning persistence, AI and external systems | `chat.process_chat` |
| `agents/` | Tool selection, context construction, prompts and workflows | `orchestrator.run_orchestrator` |
| `db/` | Parameterized SQL, transactions and startup migrations | `messages.save_chat_turn` |
| `integrations/` | Provider-specific clients and operations | `vector_store.scroll_document_chunks` |
| `core/` | Shared logging, security, HTTP and model clients | `llm.get_fast_llm` |
| `middleware/` | Request IDs, timing and rate limits | `request_logging.RequestLoggingMiddleware` |
| `templates/` | HTML email templates | `verify_email.html` |

Simple HTTP reads can use the database modules directly. Services coordinate operations that require several steps. Keep FastAPI request objects and exceptions in the HTTP layer. For post-response work the router passes `background_tasks.add_task` as a callable. Agents receive the context and identity they need from the service. Integrations never import services or workflows.

## Tech stack

| Concern | Technology | Where |
|---|---|---|
| Web framework | FastAPI + Uvicorn | `app/main.py` |
| DB driver | `asyncpg` (raw SQL, no ORM) | `app/db/*` |
| Relational DB | PostgreSQL (AWS RDS) | `app/db/migrations/schema.py` |
| Vector DB | Qdrant (dense + BM25 sparse hybrid) | `app/agents/tools/document_search.py`, `app/integrations/vector_store.py` |
| Agent orchestration | LangGraph `StateGraph` (+ sub-graphs) | `app/agents/` |
| LLM | OpenAI via `langchain-openai` (`gpt-5.4-mini-2026-03-17`, `gpt-5.4-nano`) | `app/config.py` |
| Embeddings | OpenAI `text-embedding-3-small` + FastEmbed `Qdrant/bm25` | ingestion & retriever |
| Long-term memory | Mem0 (self-hosted, backed by Qdrant) | `app/integrations/memory.py` |
| Web search | Firecrawl, Tavily, Exa (behind one tool) | `app/agents/tools/web_search.py` |
| Academic | arXiv (LangChain community), PubMed (E-utilities), Wikipedia | `app/agents/tools/academic.py`, `encyclopedia.py` |
| Doc parsing | PyMuPDF, python-docx and LlamaParse | `app/services/ingestion/parsing.py` |
| Object storage | AWS S3 via `boto3` | `app/integrations/image_storage.py` |
| Email | Resend SDK | `app/integrations/email.py` |
| Auth | `python-jose` (JWT), `bcrypt` | `app/core/security.py` |
| Rate limiting | `slowapi` | `app/middleware/rate_limit.py` |
| Observability | LangSmith (`@traceable`), structured logs w/ request IDs | `app/core/logging.py` |
| Packaging | Docker (`python:3.11-slim`), `deploy.sh` on EC2 | root |

## Lifecycle and configuration

[main.py](../app/main.py) configures logging before importing the routers, installs the middleware and handlers, and exports `app`. The deployment entry point is `app.main:app`.

[lifespan.py](../app/lifespan.py) sets provider environment defaults and opens the PostgreSQL pool. [connection.py](../app/db/connection.py) creates the pool with 2–10 connections and applies the existing migration statements in order. A failed migration closes the pool and aborts startup.

FastEmbed, Qdrant and Mem0 warm up concurrently on worker threads. Each reports its own outcome. A failed warmup can retry on first use. An `AsyncExitStack` releases the HTTP client, memory cache, vector clients and pool when the lifespan exits, including when a cleanup callback raises.

| Group | Variables |
|---|---|
| Server | `api_host`, `api_port`, `api_reload`, `app_base_url`, `max_context_chars` (default 120,000 for full-document retrieval) |
| Auth | `secret_key` (required), `algorithm=HS256`, `access_token_expire_minutes=30`, `refresh_token_expire_days=7` |
| Postgres | `postgres_user/password/host/port/db` |
| Qdrant | `qdrant_url`, `qdrant_api_key`, `qdrant_collection_name="collection"` |
| AI | `openai_api_key`, `llama_cloud_api_key`, `mem0_collection_name="praxis_memories"` |
| Web search | `firecrawl_api_key`, `tavily_api_key`, `exa_api_key` (each optional) |
| Email | `resend_api_key`, `resend_from_email`, `resend_from_name` |
| S3 | `aws_access_key_id`, `aws_secret_access_key`, `aws_s3_bucket`, `aws_s3_region="ap-south-1"` |
| LangSmith | `langchain_tracing_v2`, `langchain_api_key`, `langchain_project` |

Settings are cached by `get_settings()` in [config.py](../app/config.py). The environment names in [.env.example](../.env.example) use uppercase. Optional provider keys control availability. Without Resend, email delivery is skipped and the logs contain no verification link. Without S3, image URLs cannot be persisted. A missing LlamaParse key limits extraction to local text.

**Two configuration limits matter for compatibility.** The four SlowAPI decorators currently use fixed rates. Changing `RATE_LIMIT_*` alone has no effect. The frontend and API accept up to five images. The vision and upload code additionally apply `MAX_IMAGES_PER_MESSAGE` to accepted inputs.

## HTTP contracts

The [API reference](../README.md#-complete-rest-api-reference) lists the routes. OpenAPI is available at `/openapi.json`. The [HTTP tests](../tests/test_http.py) record all 20 method and path pairs. The frontend fetch wrapper reads `detail` on errors, refreshes credentials on eligible 401 responses, handles empty 204 responses and supplies `X-User-Timezone`.

### Authentication and profile

Paths in this table are relative to `/api/v1/auth`. [The router](../app/routers/auth.py) translates expected failures from [the auth service](../app/services/auth.py). All protected routes receive the authenticated identity through [HTTP dependencies](../app/routers/dependencies.py).

| Method & path | Auth | Rate limit | Description |
|---|---|---|---|
| `POST /register` | – | 5/min | Creates the user (bcrypt in a thread), stores a one-time verification token, sends the email in a `BackgroundTask`. Returns `TokenResponse(access_token="", refresh_token="", needs_verification=True)` — **no usable tokens**. 409 if the email exists. |
| `POST /verify-email` | – | – | Consumes the token (`UPDATE … SET is_verified=TRUE, verification_token=NULL WHERE verification_token=$1 AND is_verified=FALSE`). 400 if invalid/used. |
| `POST /login` | – | 10/min | 401 on bad credentials (same message for unknown email and wrong password), 403 if unverified, else issues access+refresh. |
| `POST /refresh` | – | – | Validates refresh token in DB, **rotates** (deletes old, issues new pair). |
| `POST /logout` | ✔ | – | Deletes one refresh token (scoped to user) or all with `logout_all_devices`. 204. |
| `GET /me` | ✔ | – | Profile + `memory_enabled`. |
| `PATCH /profile` | ✔ | – | Overwrites name/age/profession/city/state/country (empty strings → NULL). |
| `POST /forgot-password` | – | 5/min | Always returns the same 200 message (anti-enumeration). Token valid 30 min. |
| `POST /reset-password` | – | – | Validates unexpired token, bcrypt-hashes new password, clears token atomically. |

Token rotation uses one transaction in [refresh_tokens.py](../app/db/refresh_tokens.py). The previous token must still belong to this user and be valid. Only a successful deletion permits insertion of the replacement. Password hashing and checking run in worker threads. The registration and reset workflows schedule delivery only after the token is saved.

### Chat request and response

Send an authenticated `POST /api/v1/chat` request with a conversation ID and text, up to five images, or both. The optional `X-User-Timezone` header supplies the user's timezone.

```json
{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "message": "Hello",
  "images": []
}
```

A successful response uses the same shape as a message in conversation history.

```json
{
  "role": "assistant",
  "content": "Hello! How can I help?",
  "images": [],
  "metadata": { "route": "follow_up" }
}
```

The API returns `400` for missing input, `404` for an inaccessible conversation and `502` when generation fails or returns no text. Generation failures leave history unchanged. If the connection drops, check history before resending because the server may have completed the turn.

For images, the service stores a brief summary with the answer and attaches uploaded URLs to the user message in the background. Memory extraction runs only when enabled and the conversation has no documents.

1. The router rejects an empty message without images, then checks ownership. Missing and inaccessible conversations both return 404.
2. `process_chat` loads up to 30 recent messages, the document flag and the user profile concurrently. Image-only turns get a text prompt. Memory retrieval runs only when enabled.
3. `run_orchestrator` combines the user profile, recalled facts, timezone and earlier image summaries with the dialogue. The latest user message includes any attached images.
4. The central tool loop returns `(AgentRoute, answer)` after the final response. An exception or blank answer becomes a 502 before either message is written.
5. `save_chat_turn` inserts the user message, assistant message and conversation timestamp update in one transaction. It returns the user message ID. PostgreSQL fixes `CURRENT_TIMESTAMP` within the transaction, so the assistant timestamp includes a one-microsecond offset for chronological ordering.
6. The service schedules image persistence, title generation and eligible memory updates. The HTTP response contains the assistant message. FastAPI then runs the scheduled tasks in process. A worker restart can interrupt pending work.

### Tool orchestration

[Routing](../app/agents/routing.py) handles simple greetings and exact follow-ups directly. For all other requests it assembles the available tools. The request binds the user ID, conversation ID, history and timezone. The model can supply only a query. Document access is omitted entirely when the conversation has no files.

[The orchestrator](../app/agents/orchestrator.py) supplies the tool definitions to the chat model. It executes each requested batch in order, pairing each result with its tool call ID. The next model call sees all previous results and can refine its query, switch sources or answer. Only the final text goes to the chat service.

Tool exceptions return a short failure notice so another source can still be used. Duplicate requests and extra deep research calls are skipped. The default six central calls and `max_context_chars` combined evidence limit bound this loop. An unbound final call completes exhausted turns. Research has a separate bounded checklist.

Images stay in the model conversation, so a chart can be interpreted alongside document excerpts and web results. For stored metadata, `vision_agent` takes precedence over `knowledge_team`, then `research_team`, then `general`. Direct shortcuts keep `follow_up`. These labels never determine which additional tools can run.

### Document questions

```mermaid
flowchart LR
    Rewrite --> Retrieve
    Retrieve --> Evaluate
    Evaluate --> Orchestrator
    Orchestrator -->|Optional public verification| WebSearch
    WebSearch --> Orchestrator
    Orchestrator --> Synthesize
```

- The workflow can rewrite a follow-up into a standalone question. Full-document requests preserve the original intent and skip query expansion.
- Targeted retrieval can add two alternative queries. Parallel results merge with reciprocal rank fusion using `1 / (60 + rank)` per occurrence. Stable ordering resolves ties.
- [Document search](../app/agents/tools/document_search.py) builds a retriever per user and conversation. The full-document path scrolls points, sorts pages and caps the assembled context at `max_context_chars`. The targeted path uses hybrid retrieval with `rag_top_k`.
- The evaluator grades the retrieved evidence. The final answer combines that evidence with any web fallback results.

### Web search and research

[Web search](../app/agents/tools/web_search.py) chooses among configured providers. Time-sensitive queries favor Firecrawl. Research queries favor Exa. Other requests can use a model to choose. A single configured provider bypasses classification.

[Search providers](../app/integrations/search_providers.py) normalize results into `title`, `url` and `snippet`. Each provider can fall back from its SDK to direct HTTP. The tool tries the next configured provider on failure or empty results, deduplicates URLs and formats up to five sources. Credentials remain outside graph state.

[Research](../app/agents/workflows/research.py) receives a focused query and timezone. The orchestrator keeps the profile and chat history for the final response. The research checklist is limited by `max_research_iterations`. Each step can call `arxiv_search`, `pubmed_search`, `wikipedia_search` and `web_search`. A failed search records missing evidence for the reporter.

## Ingestion and data

`POST /api/v1/ingest` accepts a JSON URL and conversation ID. `POST /api/v1/ingest/file` accepts multipart fields `file` and `conversation_id`. Both return a message and `documents_stored`, which counts chunks.

| Stage | Module | Invariant |
|---|---|---|
| Request | [routers/ingest.py](../app/routers/ingest.py) | Check the scheme or upload extension, normalize the conversation ID and authorize the caller. |
| Duplicate check | [pipeline.py](../app/services/ingestion/pipeline.py) | Reject duplicate filenames case-insensitively before reading or fetching a file. |
| Source | [sources.py](../app/services/ingestion/sources.py) | Keep remote downloads and upload readers separate. Validate each requested URL, including redirects. Clean up temporary files on exit. |
| Extraction | [parsing.py](../app/services/ingestion/parsing.py) | Prefer local TXT, Markdown, PDF or DOCX text. Try LlamaParse for sparse content or PPTX. Retain partial local text if needed. |
| Indexing | [pipeline.py](../app/services/ingestion/pipeline.py) | Chunk per page, embed, upsert vectors, then set the PostgreSQL document flag and record the filename. |

The default upload and download limits are 20 MiB and 50 MiB respectively. The default recursive splitter uses 800 characters with 100 characters of overlap. Source, page number, user ID and conversation ID stay attached to each chunk. Indexing and PostgreSQL recording span separate systems. A partial failure can leave vectors or a document flag without a matching filename.

### PostgreSQL schema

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

The migration statements define indexes for user conversation lookup, chronological history, document lookup, refresh-token ownership and JSONB message metadata. See [schema.py](../app/db/migrations/schema.py) for the definitions and legacy account update.

| Message metadata | Owner | Use |
|---|---|---|
| `image_count` | User | Number of images submitted |
| `image_urls` | User | Successful S3 uploads, attached by message ID |
| `route` | Assistant | Stable route ID |
| `image_summaries` | Assistant | Brief first paragraph for later visual context |

The history endpoint returns up to 50 messages in chronological order and maps existing `metadata.image_urls` to the response's `images` list.

### Storage and cleanup

- Qdrant uses named `dense` and `sparse` vectors. Document reads match user and conversation in either top-level or nested `metadata.*` payloads. Mem0 uses its own collection keyed by user.
- The chat service skips memory writes for conversations with documents and for users with memory disabled. `PATCH /api/v1/memory/toggle` updates the preference. `DELETE /api/v1/memory` requests user-wide deletion.
- Images use `chat-images/{conversation_id}/{uuid}.{ext}` in S3. Conversation deletion attempts S3 and Qdrant cleanup concurrently before deleting the owned PostgreSQL row. Foreign keys cascade to messages and attached documents. External cleanup is best effort.
- Listing conversations schedules removal of empty threads older than one hour. Threads with messages or documents are retained.

## Extending the backend

| Change | Start here | Verify |
|---|---|---|
| Endpoint | Add a request or response model under `schemas/` and a router handler. Register new routers in `main.py`. | Authentication, ownership, validation, response and error shape |
| Business workflow | Add a function to the feature's service. Keep parameterized SQL in `db/`. | Success, failed persistence and background-task ordering |
| AI tool | Add the tool to `agents/tools/`, isolate external communication in `integrations/` and register the tool in `SEARCH_TOOLS` for both chat and research or `build_turn_tools` for chat alone. | Input scope, missing credentials, timeouts and output formatting |
| Workflow | Bind a query-only tool in `build_turn_tools` and keep request-specific data in its closure. | Asset gates, history, final text and stored metadata |
| Search provider | Add a handler and configuration entry in `integrations/search_providers.py`. Update selection instructions and settings. | Empty results, SDK and HTTP fallback, ordering and citations |
| Document format | Update extension validation and parser selection. | Unsupported, corrupt, empty and successfully indexed documents |

Use explicit imports from the module that owns the implementation. Keep the tool names, stored route values and public request and response shapes stable. Place tests beside other tests for that feature. Avoid adding a new package for a single function.

## Local checks and operations

Use the [setup instructions](../README.md) and `requirements.txt` for the runtime environment. Development checks additionally use Ruff, mypy, pytest and pytest-asyncio.

```bash
python -m ruff check app tests
python -m mypy app tests
python -m pytest
```

The tests supply isolated settings, HTTP dependency overrides and provider doubles. Keep new tests offline. Use `tests/test_ingestion_ssrf.py` for URL validation, `tests/test_db.py` for persistence and `tests/test_chat.py` for the completed-turn contract.

`GET /health` checks PostgreSQL and the shared Qdrant client. It returns 200 when healthy and 503 when degraded. Correlate HTTP logs with `X-Request-ID`. Use `LOG_LEVEL` and `NO_COLOR` to control console output.

The deployment workflow runs on qualifying pushes to `main`. The existing script replaces the container, so in-flight requests can be interrupted. Check readiness independently of container status. The current Docker build copies the build context. Keep local environment files out of that context.

# Praxis backend interview guide

## How would you describe the architecture?

Praxis is an asynchronous FastAPI application with PostgreSQL for accounts and conversations, Qdrant for document retrieval and long-term memory, and LangGraph for AI workflows. A central model can combine multiple tools. The chat service saves both sides of the turn and returns the completed answer as JSON.

The [backend guide](BACKEND_CODEBASE_GUIDE.md) covers the module map, configuration, data model and extension points. The [README](../README.md) lists the public endpoints.

## Authentication and sessions

### Why two types of tokens?

The client sends a short-lived signed access token in the Authorization header. [The authentication dependency](../app/routers/dependencies.py) verifies its type, signature, expiry and subject through the security module without querying PostgreSQL. The browser uses an opaque refresh token to request a replacement pair. The defaults are 30 minutes for access and seven days for refresh.

### JWT Payload Structure & Claims

```json
{
  "sub": "550e8400-e29b-41d4-a716-446655440000",
  "email": "user@example.com",
  "type": "access",
  "exp": 1728648000
}
```

The subject is the user ID. A protected operation uses that ID when checking conversation ownership. The email claim can accompany the identity, but it cannot grant access to a conversation.

The HTTP handlers in [routers/auth.py](../app/routers/auth.py) validate requests and map expected failures to status codes. [services/auth.py](../app/services/auth.py) handles the following account operations.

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
   |                                               |       hashing runs outside the event loop)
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
Bcrypt is CPU-intensive. The account service offloads both hashing and verification to worker threads so other requests can continue on the event loop.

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
* When Resend is unconfigured, the email integration skips delivery. Use a local test database or mock the sender to inspect a test token.

---

### Login & Authentication Flow

```
Frontend                          FastAPI Backend (POST /api/v1/auth/login)
   |                                               |
   |-- { email, password } ----------------------->|
   |                                               |-- 1. Rate limit check: 10/minute per user or IP (SlowAPI)
   |                                               |
   |                                               |-- 2. Fetch user:
   |                                               |      get_user_by_email(pool, email)
   |                                               |      -> If not found: 401 Unauthorized
   |                                               |
   |                                               |-- 3. Verify password:
   |                                               |      asyncio.to_thread(verify_password, ...)
   |                                               |      -> If invalid: 401 Unauthorized
   |                                               |      (Same response for unknown email or bad password)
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

### What happens if two refresh requests race?

1. Both requests can look up the old token and user.
2. [rotate_refresh_token](../app/db/refresh_tokens.py) attempts to delete the unexpired token for that user inside a transaction.
3. Only a transaction that deletes one row can insert its replacement. If the insert fails, the transaction rolls back.
4. The successful request returns `access_token` and `refresh_token`. A request that finds a consumed token gets 401. The frontend also shares an in-flight refresh request to avoid redundant refreshes.

Logout revokes one user's matching refresh token or all their refresh tokens. An already issued access JWT remains valid until expiry. Forgot-password requests return the same 200 response for known and unknown emails. Reset links expire after 30 minutes. The final SQL update rechecks expiry while consuming the link and replacing the password hash.

## Chat and routing

### What happens when the user sends a message?

```text
React client
  → POST /api/v1/chat
  → validate the message, identity and conversation ownership
  → load the last 30 messages, document flag and profile concurrently
  → retrieve enabled memories and prepare the AI context
  → answer directly or use tools until enough evidence is available
  → commit the user and assistant messages together
  → return one MessageResponse and run optional background tasks
```

[Chat processing](../app/services/chat.py) owns persistence. The [orchestrator](../app/agents/orchestrator.py) returns the route and text. Tool messages, partial plans and draft findings remain internal.

### Why select the newest messages before sorting them chronologically?

```sql
-- app/db/messages.py -> get_history()

WITH recent_messages AS (
    SELECT role, content, metadata, created_at
    FROM messages
    WHERE conversation_id = $1
    ORDER BY created_at DESC
    LIMIT $2
)
SELECT role, content, metadata
FROM recent_messages
ORDER BY created_at ASC;
```

The inner query limits the newest rows. The outer query puts those rows in dialogue order. The index on `(conversation_id, created_at)` supports this lookup. The UI history endpoint uses a limit of 50 while model preparation starts with 30.

### Which decisions can the model make?

[Routing](../app/agents/routing.py) skips tool selection for straightforward greetings and follow-ups. The model sees any attached images and can choose document retrieval, web search, academic searches, Wikipedia or deep research. It can use one lookup to form the next query.

For example, a request to compare an uploaded chart to the latest research can involve visual analysis, a private file lookup and several public references. Each tool response goes back to the model under the matching call ID. Only one assistant answer is stored. The historical route label describes the primary capability used.

The default cap is six tool requests per turn. Duplicate requests consume budget without repeating the lookup. When the budget runs out, the model gets one last call to answer without tools.

The model cannot choose another user's identity. [Document search](../app/agents/tools/document_search.py) binds the authenticated user and authorized conversation when building the tool. Both identifiers are applied to hybrid retrieval and full-document scrolling.

### How does document Q&A handle incomplete evidence?

The workflow can rewrite the question using history and expand it into several targeted searches. Reciprocal rank fusion adds `1 / (60 + rank)` for each occurrence of a chunk. A full-document request skips expansion and reads the conversation's chunks in page order. An evaluator grades the excerpts. The central model decides whether to supplement them with public sources. The final synthesis returns one answer.

### What happens when answer generation fails?

An exception or empty answer produces a 502 before any message is saved. On success, [save_chat_turn](../app/db/messages.py) writes the user row, assistant row and conversation timestamp in one transaction. Only then does the service schedule image storage, title generation and eligible memory extraction.

The transaction protects the two rows from a partial write. A client that loses the response after commit cannot assume that retrying is idempotent. The API currently has no request deduplication key.

## Memory, ingestion and storage

### How does a later turn refer to an earlier image?

The user message records an image count. A successful upload adds URLs to that message by ID. The vision response carries a short image summary in its metadata. [Context preparation](../app/agents/context.py) includes up to five recent image summaries or upload counts. The history endpoint exposes available URLs as `images`.

### How are personal memories separated from document content?

The chat service retrieves memories for a user only when memory is enabled. It schedules a write only when memory is enabled and the conversation has no attached documents. This keeps facts extracted from attached files out of cross-conversation memory.

### Why separate ingestion into three modules?

- [Sources](../app/services/ingestion/sources.py) provides temporary files from checked URLs or bounded multipart reads. Redirect destinations are checked before requests.
- [Parsing](../app/services/ingestion/parsing.py) tries local extraction first. Sparse results can use LlamaParse. Partial local text remains available if cloud extraction fails.
- [The pipeline](../app/services/ingestion/pipeline.py) rejects duplicate filenames before opening the source. It chunks pages, stores dense and sparse vectors, then updates the document flag and filename in PostgreSQL.

PostgreSQL and Qdrant have independent write boundaries. A failure between the two can leave orphaned vectors. Conversation deletion attempts vector and S3 cleanup concurrently, then deletes the authorized PostgreSQL row. The [database diagram](BACKEND_CODEBASE_GUIDE.md#postgresql-schema) shows the cascades.

## Operations and trade-offs

### Where does concurrency help?

Independent PostgreSQL reads run through `asyncio.gather`. Blocking password work, document parsing, embeddings and memory retrieval run in worker threads. FastAPI runs synchronous background functions in its thread pool. Background work is local to the worker and can be lost during restart.

### How are failures handled at startup?

The PostgreSQL pool and migrations must succeed. The [lifespan](../app/lifespan.py) treats optional warmups independently and logs each failure. Shutdown attempts all registered cleanup callbacks. `GET /health` reports PostgreSQL and Qdrant availability with a 200 or 503.

### How would you add a provider?

Implement the client in [search_providers.py](../app/integrations/search_providers.py), normalize the response to title, URL and snippet, register the configuration key and update [selection rules](../app/agents/tools/web_search.py). Test primary success, missing credentials, empty responses, fallback order and citation formatting.

### What should a refactor preserve?

Keep the HTTP methods, request and response models, authorization checks, error bodies, route IDs, stored metadata and data filters stable. The [HTTP tests](../tests/test_http.py) record the public operations. The [chat tests](../tests/test_chat.py) exercise the completed-turn behavior with offline doubles.

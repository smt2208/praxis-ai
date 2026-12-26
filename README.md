# Praxis 🧠

**Praxis** is a chat application built with **FastAPI**, **LangGraph**, **PostgreSQL (asyncpg)** and **Qdrant**. It supports document retrieval, web search, visual analysis and academic research.

The central orchestrator can answer directly or combine several tools in one turn. It can inspect attached images, consult private documents and compare findings with public research before returning one complete JSON message.

---

## 🏗 Architecture & Flow

The backend loads conversation history, user preferences and document status from storage on each request. PostgreSQL stores messages and session records. Model clients, rate-limit counters and pending background tasks are local to each worker.

```mermaid
flowchart TD
    %% Styling
    classDef client fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef api fill:#1e1b4b,stroke:#818cf8,stroke-width:2px,color:#f8fafc;
    classDef agent fill:#31104b,stroke:#c084fc,stroke-width:2px,color:#f8fafc;
    classDef db fill:#064e3b,stroke:#34d399,stroke-width:2px,color:#f8fafc;

    %% Components
    User[👤 React 19 Frontend Client]:::client
    API[⚡ FastAPI Backend - /api/v1/chat]:::api
    DB[(🐘 PostgreSQL Database)]:::db
    Qdrant[(💠 Qdrant Hybrid Vector Store)]:::db
    Tools[(🌐 Web / ArXiv / PubMed / Wikipedia)]:::db

    Chat[Chat service]:::api
    Agent{Central orchestrator}:::agent
    Docs[Conversation document search]:::agent
    Research[Deep research]:::agent

    User -->|Authenticated message and optional images| API
    API --> Chat
    Chat -->|Load scoped context| DB
    Chat --> Agent
    Agent <-->|When files are attached| Docs
    Docs --> Qdrant
    Agent <-->|Focused searches| Tools
    Agent <-->|Multi-step reports| Research
    Research --> Tools
    Agent -->|Final answer| Chat
    Chat -->|Save both messages| DB
    Chat -->|One assistant message| API
    API -->|JSON reply| User
```

---

## 🛠 Technology Stack

### Backend
- **Runtime & Web Framework:** Python 3.11+, FastAPI $\ge$ 0.115.0, Uvicorn $\ge$ 0.30.0 (ASGI)
- **Multi-Agent Orchestration:** LangGraph $\ge$ 0.3.0 (`StateGraph`, conditional edges, `ainvoke`), LangChain $\ge$ 1.0.0
- **LLM Providers:** OpenAI API (`gpt-5.4-mini-2026-03-17` for primary reasoning and synthesis, `gpt-5.4-nano` for fast evaluation and query expansion)
- **Database & Persistence:** PostgreSQL via asynchronous `asyncpg` connection pool with dedicated B-Tree lookup indexes
- **Vector Search & Retrieval:** Qdrant Client $\ge$ 1.11.0 (Hybrid search: dense 1536-dim OpenAI `text-embedding-3-small` + sparse FastEmbed BM25)
- **Document Parsing:** PyMuPDF (C-level sub-second PDF extraction), python-docx (DOCX extraction), LlamaParse (cloud fallback for complex layouts)
- **Semantic Long-Term Memory:** Mem0 (`mem0ai`) backed by self-hosted Qdrant collections
- **Authentication & Security:** JWT (python-jose, HS256), Bcrypt password hashing offloaded to thread pools, Slowapi rate limiting
- **Transactional Email:** Resend Python SDK (Account verification, password reset links)

### Frontend
- **Framework & Build Tool:** React 19, Vite 8
- **Markdown & Rendering:** React Markdown, Remark GFM
- **Icons & Styling:** Lucide React, Glassmorphic CSS design system with Dark/Light theme toggle
- The React client uses the Fetch API with JSON requests and automatic token refresh.

---

## ✨ Key Capabilities

1. **Chat turns**
   - The client shows a pending indicator until the complete Markdown reply arrives.
   - PostgreSQL saves both messages in one transaction after successful generation.

2. **Multi-tool chat**
   - The [orchestrator](app/agents/orchestrator.py) can call multiple tools in one batch or use previous findings to make a follow-up lookup.
   - [Tool selection](app/agents/routing.py) binds document access to the authenticated user and conversation. Simple greetings and unambiguous follow-ups skip tool selection.
   - **Document Q&A (`app/agents/workflows/document_qa.py`):**
     - Corrective RAG (CRAG) pipeline: resolves ambiguous pronouns against chat history.
     - Multi-query expansion ($3\times$ query variants) with Reciprocal Rank Fusion (RRF) deduplication.
     - An evidence assessment helps the orchestrator decide whether another source is needed.
   - **Deep research (`app/agents/workflows/research.py`):**
     - Multi-step research planner generating an actionable checklist.
     - Autonomous tool execution across **ArXiv**, **PubMed (NCBI)**, **Wikipedia**, and live **Web Search**.
   - **Image analysis (`app/agents/workflows/vision.py`):**
     - Analyzes up to 5 base64 data URI images per prompt for diagram interpretation, visual Q&A, and screenshot OCR.
     - The same multimodal model can request document excerpts and public searches while analyzing images.

3. **Production Reliability & Enterprise Security:**
   - Startup warms the sparse embedding model, Qdrant and Mem0 independently. An optional warmup failure is logged and can be retried on demand.
   - The full-document retrieval path caps its assembled context at `max_context_chars` (120,000 by default).
   - **Dual Token Rotation:** 30-minute JWT access tokens combined with 7-day opaque database-backed refresh tokens with single-use rotation.
   - SlowAPI limits requests by authenticated user ID or client IP. Registration and password recovery allow 5/min, login 10/min and chat 7/min.

---

## ⚡ Async Architecture

The [chat service](app/services/chat.py) loads history, document status and the user profile concurrently. It retrieves enabled memories and waits for the orchestrator’s final answer. PostgreSQL commits both messages before the client receives the answer.

The [auth service](app/services/auth.py) offloads bcrypt work to threads. Document extraction, chunking, embedding and synchronous memory calls also run off the event loop. FastAPI runs scheduled email, image, title and memory tasks after the response.

See the [backend guide](docs/BACKEND_CODEBASE_GUIDE.md) for ownership checks, integration boundaries and extension examples. The [interview guide](docs/INTERVIEW_GUIDE.md) explains the trade-offs behind the design.

---

## Chat request and response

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

---

## 📂 Project Structure

```text
praxis-ai/
├── app/
│   ├── main.py                 # FastAPI assembly, middleware and error responses
│   ├── config.py               # Pydantic settings
│   ├── lifespan.py             # Startup, warmup and shutdown
│   ├── core/                   # Security, logging, HTTP and LLM clients
│   ├── middleware/             # Request IDs, access logs and rate limits
│   ├── routers/                # HTTP endpoints and request dependencies
│   ├── schemas/                # Pydantic request and response contracts
│   ├── services/
│   │   ├── auth.py             # Accounts, sessions and profile updates
│   │   ├── chat.py             # Load context, generate, persist and schedule work
│   │   ├── conversations.py    # Coordinate asset and conversation deletion
│   │   └── ingestion/          # Sources, parsing and indexing pipeline
│   ├── db/                     # asyncpg queries, transactions and migrations
│   ├── integrations/           # Email, S3, Mem0, Qdrant and search providers
│   ├── templates/              # Verification and password-reset emails
│   └── agents/
│       ├── orchestrator.py     # Central model and bounded tool loop
│       ├── routing.py          # Available tools, shortcuts and history labels
│       ├── types.py            # Stable route IDs
│       ├── context.py          # History, profile, images and local time
│       ├── tools/              # Web, document, academic and encyclopedia searches
│       ├── workflows/          # General, document Q&A, research and vision
│       └── prompts/            # Model instructions
├── tests/                      # Backend contracts and behavior by feature
├── docs/                       # Backend walkthrough and interview guide
├── frontend/                   # React 19 + Vite 8 SPA Client
│   ├── src/
│   │   ├── components/         # ChatWindow, Sidebar, MessageItem, AuthModal, etc.
│   │   ├── context/            # AuthContext & ThemeContext providers
│   │   ├── hooks/              # useChat & useFileUpload
│   │   ├── services/           # Axios-free Fetch API client with auto-refresh
│   │   └── styles/             # Glassmorphic CSS design system
│   └── package.json
├── Dockerfile                  # Production Python 3.11 container definition
├── deploy.sh                   # AWS EC2 container deployment script
└── requirements.txt            # Production Python backend dependencies
```

---

## 📊 Database Schema & Indexes

Praxis runs on **PostgreSQL** with UUID primary keys (`pgcrypto`):

```mermaid
erDiagram
    users ||--o{ conversations : owns
    users ||--o{ refresh_tokens : has
    conversations ||--o{ messages : contains
    conversations ||--o{ conversation_documents : includes

    users {
        uuid id PK
        varchar email UK
        text hashed_password
        boolean is_verified
        text verification_token
        text password_reset_token
        timestamp password_reset_expires_at
        varchar full_name
        int age
        varchar profession
        varchar city
        varchar state
        varchar country
        boolean memory_enabled
        timestamp created_at
    }

    conversations {
        uuid id PK
        uuid user_id FK
        varchar title
        boolean has_documents
        timestamp created_at
        timestamp updated_at
    }

    messages {
        uuid id PK
        uuid conversation_id FK
        varchar role
        text content
        jsonb metadata
        timestamp created_at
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

### High-Performance Lookup Indexes
To maintain fast queries under heavy concurrent loads, the following indexes are automatically created at startup:
- `idx_conversations_user_id` on `conversations (user_id)`
- `idx_messages_conversation_id_created` on `messages (conversation_id, created_at ASC)`
- `idx_conv_docs_conversation_id` on `conversation_documents (conversation_id)`
- `idx_refresh_tokens_user_id` on `refresh_tokens (user_id)`

---

## 🚀 Setup & Local Installation

### Windows and Docker Desktop

See [Local setup](docs/LOCAL_SETUP.md) for credentials, service addresses and troubleshooting. From the repository root, set up an ignored `.env` using [.env.example](.env.example), then run one of the following commands.

```powershell
# Update dev and start PostgreSQL, Qdrant, FastAPI and Vite
.\deploy-local.ps1

# Run the current checkout without switching branches
.\deploy-local.ps1 -SkipPull
```

### Manual setup

For running the application outside Docker use Python 3.11 or 3.12 and Node 22.12+ with npm. Set the host database URLs and credentials in `.env`. You can use the same local databases as the launcher.

```bash
docker compose -f compose.local.yaml up -d --wait postgres qdrant
```

### Install dependencies for manual setup

```bash
# Backend dependencies
pip install -r requirements.txt

# Frontend dependencies
cd frontend
npm ci
cd ..
```

---

## 💻 Development & Execution Commands

### Running Locally

```bash
# 1. Start the FastAPI backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 2. In a separate terminal, start the React frontend
cd frontend
npm run dev
```
- Backend API: `http://localhost:8000`
- Interactive OpenAPI / Swagger Documentation: `http://localhost:8000/docs`
- Frontend UI: `http://localhost:5173`

### Code Quality, Linting & Build Verification

```bash
# Static checks
python -m ruff check app tests
python -m mypy app tests

# Offline backend tests with pytest and pytest-asyncio installed
python -m pytest

# Run Frontend linting (Oxlint)
cd frontend
npm run lint

# Build the Frontend production bundle (Vite)
npm run build
```

---

## 📡 Complete REST API Reference

### 🔐 Authentication (`/api/v1/auth`)

| Method | Endpoint | Rate Limit | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | 5/min | Registers user and sends verification email. |
| `POST` | `/api/v1/auth/verify-email` | — | Consumes one-time verification token to activate account. |
| `POST` | `/api/v1/auth/login` | 10/min | Authenticates email + password; returns access & refresh tokens. |
| `POST` | `/api/v1/auth/refresh` | — | Rotates refresh token; returns fresh access & refresh token pair. |
| `POST` | `/api/v1/auth/logout` | — | Revokes refresh token(s) to terminate session. |
| `GET` | `/api/v1/auth/me` | — | Returns current user profile and memory preferences (Bearer JWT required). |
| `POST` | `/api/v1/auth/forgot-password` | — | Generates and emails a 30-minute password reset link. |
| `POST` | `/api/v1/auth/reset-password` | — | Resets user password using the one-time reset token. |
| `PATCH` | `/api/v1/auth/profile` | — | Updates extended user profile fields (full name, age, location, etc.). |

### 💬 Chat (`/api/v1`)

| Method | Endpoint | Rate Limit | Description |
|---|---|---|---|
| `POST` | `/api/v1/chat` | 7/min | Send a conversation ID and text or images. Returns one assistant message as JSON. |

### 🗂️ Conversations (`/api/v1/conversations`)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/v1/conversations` | Returns all active conversation threads for authenticated user. |
| `POST` | `/api/v1/conversations` | Creates a new conversation thread (`{"title": "..."}`). |
| `GET` | `/api/v1/conversations/{id}/messages` | Fetches up to 50 recent messages for the conversation. |
| `GET` | `/api/v1/conversations/{id}/documents` | Returns list of filenames ingested into this conversation. |
| `DELETE` | `/api/v1/conversations/{id}` | Purges Qdrant vector chunks and deletes conversation from PostgreSQL. |

### 📄 Ingestion (`/api/v1/ingest`)

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/ingest` | Ingests and embeds a document from a publicly accessible URL. |
| `POST` | `/api/v1/ingest/file` | Multipart file upload (PDF, DOCX, PPTX, TXT, MD $\le$ 20 MB). |

### 🧠 Semantic Memory (`/api/v1/memory`)

| Method | Endpoint | Description |
|---|---|---|
| `PATCH` | `/api/v1/memory/toggle` | Enables or disables long-term semantic memory for the user (`{"enabled": bool}`). |
| `DELETE` | `/api/v1/memory` | Purges all stored Mem0 semantic memories for the authenticated user. |

### 🩺 System Health

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Verifies PostgreSQL pool connection and Qdrant cluster responsiveness. |

---

## 🚢 Production Deployment

The project includes production-ready containerization and deployment automation for AWS EC2:

### 1. Docker Build & Run
The included [`Dockerfile`](Dockerfile) is based on `python:3.11-slim`:

```bash
# Build the Docker image
docker build -t praxis-backend .

# Run the container with your production environment file
docker run -d \
  --name praxis-api-container \
  --restart unless-stopped \
  -p 8000:8000 \
  --env-file .env \
  praxis-backend
```

### 2. Reverse Proxy Configuration (Nginx / Cloudflare)
Allow enough time for a complete response, especially for deep research. Check the timeout of every proxy between the browser and FastAPI.

```nginx
location /api/v1/chat {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Connection '';
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    proxy_cache off;
    proxy_read_timeout 300s;
}
```

---

## 🛠 Troubleshooting & Implementation Notes

The rate-limit decorators currently use fixed values. The `RATE_LIMIT_*` settings are reserved and changing them has no effect. The API and frontend accept at most five images per message. `MAX_IMAGES_PER_MESSAGE` caps processing and storage within that limit.

- **Email Gate on Login:** Newly registered accounts require email verification before `POST /api/v1/auth/login` succeeds. In local development environments without Resend configured, verification tokens can be retrieved directly from the `users` table (`SELECT verification_token FROM users WHERE email = '...';`) and verified via `/api/v1/auth/verify-email`.
- **Empty Conversation Auto-Prune:** `GET /api/v1/conversations` automatically prunes abandoned threads that have no messages and no attached documents, with a 1-hour grace window (`created_at < CURRENT_TIMESTAMP - INTERVAL '1 hour'`) to ensure newly created tabs aren't deleted before the user sends their first query.

## Chat tools and limits

For example, ask “Compare the chart with my uploaded report and check the latest published figures.” The model sees the image directly, can retrieve scoped excerpts and request web searches, then writes one comparison. Intermediate messages stay inside the turn.

| Tool | Purpose |
|---|---|
| `knowledge_base_search` | Retrieve and grade excerpts from files in the current conversation |
| `web_search` | Find current public information with provider fallback |
| `arxiv_search`, `pubmed_search`, `wikipedia_search` | Look up specific papers, articles and references |
| `deep_research` | Run a bounded multi-source investigation once per turn |

`MAX_TOOL_CALLS_PER_TURN` defaults to 6 and accepts 1–12. Each model-requested call consumes a slot, including rejected or repeated calls. The existing `MAX_CONTEXT_CHARS` limits combined tool output. The model gets one final opportunity to answer without tools if either limit is reached. Deep research retains its separate `MAX_RESEARCH_ITERATIONS` limit.

`metadata.route` preserves one history label. Image turns use `vision_agent`. Other tool-assisted turns prioritize `knowledge_team` for document lookups, then `research_team` for deep research, then `general`. Direct conversational shortcuts use `follow_up`.

Add a query-based public lookup to [SEARCH_TOOLS](app/agents/tools/__init__.py) to share it with research, or bind a request-scoped capability in [build_turn_tools](app/agents/routing.py). Keep user and conversation IDs in server code and describe tool selection in [the chat prompt](app/agents/prompts/general.py).

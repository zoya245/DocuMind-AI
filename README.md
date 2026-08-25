# RAG Assistant — Complete Application Documentation

A production-style, fully local **Retrieval-Augmented Generation (RAG)** application: users upload documents (PDF/TXT/MD), the system ingests them into a vector database, and then answers questions **grounded in those documents** with inline citations — entirely offline via local ML models and a local LLM.

| | |
|---|---|
| **Backend** | Django 5 + DRF + Clerk JWT verification + PostgreSQL/pgvector + Redis/Celery |
| **Frontend** | Next.js 15 (App Router) + React 19 + Tailwind v4 + shadcn/ui + Clerk auth |
| **AI Stack** | SentenceTransformers embeddings + hybrid retrieval (vector + BM25) + cross-encoder reranking + Ollama (`llama3.2:3b`) |
| **Deployment** | Docker Compose (5 services) or manual dev servers |

---

## Table of Contents

1. [What the App Does](#1-what-the-app-does)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Repository Structure](#3-repository-structure)
4. [Backend](#4-backend)
   - 4.1 [Project Layout](#41-backend-project-layout)
   - 4.2 [Settings & Configuration](#42-settings--configuration)
   - 4.3 [Database Models](#43-database-models)
   - 4.4 [Database Migrations & Indexes](#44-database-migrations--indexes)
   - 4.5 [API Reference](#45-api-reference)
   - 4.6 [Authentication Flow](#46-authentication-flow-clerk)
   - 4.7 [Document Ingestion Pipeline](#47-document-ingestion-pipeline)
   - 4.8 [Chunking Strategies](#48-chunking-strategies)
   - 4.9 [Embeddings](#49-embeddings)
   - 4.10 [Retrieval Engine (Hybrid)](#410-retrieval-engine-hybrid)
   - 4.11 [Answer Generation & Prompting](#411-answer-generation--prompting)
   - 4.12 [SSE Streaming Protocol](#412-sse-streaming-protocol)
   - 4.13 [Celery Tasks](#413-celery-tasks)
   - 4.14 [Permissions, Serializers & Admin](#414-permissions-serializers--admin)
5. [Frontend](#5-frontend)
   - 5.1 [Tech Stack](#51-tech-stack)
   - 5.2 [Routes & Pages](#52-routes--pages)
   - 5.3 [Component Tree](#53-component-tree)
   - 5.4 [API Client Layer](#54-api-client-layer-libapits--libauthts)
   - 5.5 [Hooks & State Management](#55-hooks--state-management)
   - 5.6 [Streaming on the Client](#56-streaming-on-the-client-use-query-streamts)
   - 5.7 [Styling & Theming](#57-styling--theming)
   - 5.8 [Rendering & Bundle Strategy](#58-rendering--bundle-strategy)
6. [Infrastructure & Deployment](#6-infrastructure--deployment)
7. [Environment Variables Reference](#7-environment-variables-reference)
8. [RAG Tunables Reference](#8-rag-tunables-reference)
9. [Utility Scripts](#9-utility-scripts)
10. [Running the App](#10-running-the-app)
11. [End-to-End Data Flows](#11-end-to-end-data-flows)
12. [Design Notes, Gaps & Known Limitations](#12-design-notes-gaps--known-limitations)

---

## 1. What the App Does

The application is a **private, per-user document Q&A workspace**:

1. **Sign in** through **Clerk** (email/password or social login — session managed by Clerk).
2. **Upload documents** (`.pdf`, `.txt`, `.md`, ≤ 20 MB) via drag-and-drop.
3. Documents are processed **asynchronously**: text extraction → chunking → embedding → storage in PostgreSQL with the `pgvector` extension.
4. **Ask questions** in a ChatGPT-like interface. The backend:
   - retrieves the most relevant chunks using **hybrid search** (semantic vectors + keyword BM25),
   - fuses and **reranks** them with a cross-encoder,
   - feeds them to a **local LLM (Ollama / llama3.2:3b)** which streams an answer token-by-token,
   - returns **citations** (`[Source N]`) mapped back to the originating documents.
5. Conversations and messages are persisted; every assistant message stores its sources with relevance scores.

Everything runs locally — no external AI APIs. The embedding model, reranker, and LLM are all self-hosted, making this suitable for confidential/private corpora (the sample data includes Moroccan *Bulletin Officiel* legal texts, hence the strong French-language support).

---

## 2. High-Level Architecture

```mermaid
flowchart TD
    UI["BROWSER — Next.js 15 SPA (React 19)<br/>Sidebar · Chat (SSE stream) · Library"]

    subgraph DJANGO["DJANGO BACKEND (:8000)"]
        VIEWS["DRF Views<br/>Auth (Clerk JWKS) · Documents CRUD<br/>Conversations CRUD · QueryView (SSE)"]
        SVC["Services layer<br/>ingestion.py · chunking.py<br/>retrieval.py · generation.py"]
        VIEWS --> SVC
    end

    WORKER["CELERY WORKER (thread pool)<br/>ingest_document_task:<br/>extract → chunk → embed → insert"]
    REDIS[("REDIS 7 (:6379)<br/>broker + results")]
    PG[("POSTGRESQL 16 + pgvector (:5432)<br/>rag_document · rag_chunk<br/>(vector(1024) + HNSW idx + tsvector GIN idx)<br/>rag_conversation · rag_message")]

    UI -- "REST (JSON, Bearer)" --> VIEWS
    UI -- "POST /query (SSE stream)" --> VIEWS
    UI -- "GET /media" --> DJANGO
    VIEWS -- ".delay()" --> REDIS
    REDIS --> WORKER
    WORKER --> PG
    SVC -- "prompt stream" --> OLLAMA["OLLAMA llama3.2:3b (:11434)<br/>streaming answer generation"]
```

Local ML models (loaded once, cached in-process):
- `intfloat/multilingual-e5-large` → embeddings (1024-dim)
- `cross-encoder/ms-marco-MiniLM-L-6-v2` → reranking
- Ollama `llama3.2:3b` (:11434) → answer generation (streaming)

---

## 3. Repository Structure

```
RAG_demo/
├── docker-compose.yml           # 5-service orchestration (db, redis, backend, worker, beat)
├── .env / .env.example          # environment configuration
├── requirements-skeleton.txt    # deps for the early prototype script
│
├── backend/                     # Django project
│   ├── manage.py
│   ├── Dockerfile               # python:3.11-slim image
│   ├── requirements.txt
│   ├── reindex.py               # offline re-chunk/re-embed maintenance script
│   ├── config/                  # Django project package
│   │   ├── settings.py          # all Django + RAG configuration
│   │   ├── urls.py              # root URLconf (+ Swagger/ReDoc)
│   │   ├── celery.py            # Celery app bootstrap
│   │   └── wsgi.py / asgi.py
│   ├── rag/                     # the main app
│   │   ├── models.py            # Document, Chunk, Conversation, Message
│   │   ├── views.py             # 8 API views incl. SSE QueryView
│   │   ├── urls.py              # /api/ routes
│   │   ├── serializers.py
│   │   ├── permissions.py       # IsOwner
│   │   ├── admin.py
│   │   ├── tasks.py             # Celery ingestion task
│   │   ├── authentication.py    # Clerk JWT authentication (JWKS verify + user provisioning)
│   │   ├── migrations/          # 0001–0008 (UUID-native schema, HNSW + tsvector indexes)
│   │   └── services/
│   │       ├── config.py        # centralized RAG tunables
│   │       ├── chunking.py      # recursive + LLM chunkers
│   │       ├── ingestion.py     # extract / embed / store orchestrator
│   │       ├── retrieval.py     # hybrid retrieval engine
│   │       └── generation.py    # prompt assembly + Ollama streaming
│   └── media/documents/YYYY/MM/ # uploaded files
│
├── frontend/                    # Next.js 15 client
│   ├── package.json / next.config.ts / tsconfig.json
│   └── src/
│       ├── app/                 # routes: /, /login, /sign-in, /sign-up, /chat,
│       │                        #   /chat/[conversationId], /library, /documents/[id]
│       ├── components/          # app shell, nav rail, chat, documents/library,
│       │                        #   sidebar, markdown renderer, ui/ primitives
│       ├── hooks/               # use-conversations, use-documents, use-query-stream
│       ├── lib/                 # api.ts, auth.ts (Clerk token bridge), utils.ts
│       └── types/api.ts         # shared TypeScript interfaces
│
├── benchmark_ingestion.py       # offline benchmark of extract/chunk/embed
├── test_pipeline.py             # end-to-end pipeline smoke test
├── rag_skeleton.py              # original single-file prototype
├── create_sample_pdf.py         # generates sample.pdf fixtures
├── sample.pdf                   # generated fixture
├── *.pdf                        # source/reference documents (thesis, Bulletins Officiels)
└── BACKEND_ARCHITECTURE.md, PROGRESS.md, conception-local-rag-assistant.md,
    CDC_RAG_Django_NextJS.md     # design/spec documents written during development
```

---

## 4. Backend

### 4.1 Backend Project Layout

Two packages:

- **`config/`** — the Django project: settings, root URLs, Celery bootstrap, WSGI/ASGI entry points.
- **`rag/`** — the single feature app ("RAG Assistant") containing models, API views, serializers, permissions, admin, the Celery task, migrations, and the `services/` layer where all AI logic lives.

`config/__init__.py` imports the Celery app so Django autodiscovers tasks; `config/celery.py` creates `Celery("config")`, reads `CELERY_*`-prefixed settings, and calls `autodiscover_tasks()`.

### 4.2 Settings & Configuration

`config/settings.py` loads `.env` via `python-dotenv`.

**Installed apps:** Django core (`admin`, `auth`, …) + `rest_framework`, `rest_framework_simplejwt`, `corsheaders`, `drf_spectacular`, and local `rag`.

**Middleware:** standard Django stack with `CorsMiddleware` inserted high (before `CommonMiddleware`).

**Database:** PostgreSQL via psycopg2 — env-driven (`POSTGRES_DB=rag_demo`, `POSTGRES_USER=rag_user`, `POSTGRES_PASSWORD=rag_password`, `POSTGRES_HOST=db`, port 5432).

**Celery/Redis:** broker *and* result backend both point at `REDIS_URL` (default `redis://localhost:6379/0`); JSON-only serialization; UTC timezone; **thread pool** worker (`CELERY_WORKER_POOL = "threads"`).

**DRF:** `ClerkAuthentication` primary + `JWTAuthentication` fallback, `IsAuthenticated` default permission, page pagination (`PAGE_SIZE=20`), drf-spectacular schema.

**Clerk:** `CLERK_ISSUER` (or `CLERK_PUBLISHABLE_KEY`, from which the issuer domain is derived — in dev the key is also auto-read from `frontend/.env.local`), `CLERK_ALLOWED_ORIGINS` (defaults to `CORS_ALLOWED_ORIGINS`) checked against token `azp`. See `rag/authentication.py` and §4.6.

**SimpleJWT:** kept as a fallback authenticator for admin tooling / legacy scripts — access **15 min**, refresh **7 days**, rotation enabled. The `/api/auth/*` endpoints still exist but are unused by the frontend.

**CORS:** `CORS_ALLOWED_ORIGINS` from env (default `http://localhost:3000`).

**Media:** stored under `media/`, but **never served by Django** — files stream through owner-authenticated API views (`DocumentFileView` / `DocumentThumbnailView`). A real deployment should move storage to Nginx/S3/CDN.

All RAG-specific values are read in `rag/services/config.py` through `getattr(settings, ..., fallback)` so every knob has a safe default — see §8 for the complete table.

### 4.3 Database Models

Four models (`rag/models.py`). Every model uses a **UUID primary key** (`UUIDField, default=uuid.uuid4`); all FKs are UUIDs too — ids are safe to expose and stable across environments.

#### `Document`
| Field | Type | Notes |
|---|---|---|
| `owner` | FK → User (CASCADE) | related_name `documents`; per-user isolation |
| `title` | CharField(255) | set to the uploaded filename |
| `file` | FileField | `upload_to="documents/%Y/%m/"` |
| `file_type` | CharField(10) | `pdf` / `txt` / `md` |
| `status` | CharField choices | `pending` → `processing` → `ready` \| `error` |
| `chunk_count` | PositiveIntegerField | filled after ingestion |
| `error_message` | TextField | populated when status = error |
| `created_at` / `updated_at` | DateTimeField | auto timestamps |

#### `Chunk`
| Field | Type | Notes |
|---|---|---|
| `document` | FK → Document (CASCADE) | related_name `chunks` |
| `text` | TextField | chunk content |
| `position` | PositiveIntegerField | ordering within document |
| `embedding` | **pgvector `VectorField(dimensions=1024)`**, nullable | semantic vector |
| `token_count` | PositiveIntegerField | naive whitespace word count |
| `created_at` | DateTimeField | |

#### `Conversation`
`owner` (FK), `title` (default `"New Conversation"`), `created_at`, `is_archived`.

#### `Message`
`conversation` (FK CASCADE), `role` (`user` | `assistant`), `content` (TextField), **`sources` (JSONField, default `[]`)** — persists citations as `{document, excerpt (≤200 chars), score}`, `created_at`.

### 4.4 Database Migrations & Indexes

| Migration | Purpose |
|---|---|
| `0001_initial` | All four tables — **rewritten to create UUID keys natively** (`UUIDField` pks/fks; Postgres cannot `ALTER integer → uuid`). Generated on Django 5.2.17. |
| `0002_add_embedding_hnsw_index` | Raw SQL: **HNSW index** on `embedding` with cosine ops (`rag_chunk_embedding_hnsw`) → fast approximate nearest-neighbor search. |
| `0003_add_text_search_tsvector` | Raw SQL: generated `text_search tsvector` column + **GIN index** (`rag_chunk_text_search_gin`) enabling BM25-style full-text ranking. Initially English config. |
| `0004_fix_bm25_french_language` | Drops & recreates the tsvector with `'french'` config (Postgres can't ALTER generated columns) since the corpus is largely French. |

### 4.5 API Reference

Root URLconf mounts: `admin/`, `api/` (app routes), `api/schema/`, `api/docs/` (Swagger UI), `api/redoc/` (ReDoc), and `media/` in DEBUG.

All endpoints below are prefixed with `/api/`. Everything except `auth/*` requires a Bearer token (a **Clerk session JWT**) and is filtered to objects owned by the requesting user.

| Method | Endpoint | View | Description |
|---|---|---|---|
| POST | `/api/auth/login/` | `LoginView` | *Legacy* `{username, password}` → `{access, refresh}` (unused by the frontend) |
| POST | `/api/auth/refresh/` | `TokenRefreshView` | *Legacy* `{refresh}` → new `{access}` (unused by the frontend) |
| GET | `/api/documents/` | `DocumentListCreateView` | Paginated list of own documents |
| POST | `/api/documents/` | ↑ (multipart) | Upload file → validates type/size → creates `Document(pending)` → dispatches Celery ingestion |
| GET | `/api/documents/{id}/` | `DocumentDetailView` | Own document detail |
| DELETE | `/api/documents/{id}/` | ↑ | Delete document (chunks cascade) |
| GET | `/api/conversations/` | `ConversationListCreateView` | List own conversations |
| POST | `/api/conversations/` | ↑ | Create conversation `{title}` |
| DELETE | `/api/conversations/{id}/` | `ConversationDeleteView` | Delete conversation |
| GET | `/api/conversations/{id}/messages/` | `MessageListView` | Paginated messages of a conversation |
| POST | `/api/conversations/{id}/query/` | `QueryView` | Ask `{question}` → **SSE stream** of tokens + final sources |

**QueryView behavior in detail:**
1. Loads the conversation owned by the requester (404 otherwise); validates `question` (≤ 2000 chars).
2. Persists the user `Message`.
3. Streams the answer (see §4.12), then persists the assistant `Message` including its `sources` JSON.

### 4.6 Authentication Flow (Clerk)

Identity is fully delegated to **Clerk** (clerk.com); Django never sees passwords.

1. The browser authenticates with Clerk via hosted components (`<SignIn />` at `/login` / `/sign-in`, `<SignUp />` at `/sign-up`). Clerk's `middleware.ts` (`clerkMiddleware`) protects app routes and manages the session.
2. Every API call attaches the short-lived **Clerk session JWT**: `Authorization: Bearer <token>` (`getToken()` → token bridge in `lib/auth.ts`).
3. `rag/authentication.py` (`ClerkAuthentication`):
   - fetches and caches Clerk's **JWKS** from `{issuer}/.well-known/jwks.json`,
   - verifies the RS256 signature + expiry + issuer,
   - rejects tokens whose `azp` (authorized party) is not in `CLERK_ALLOWED_ORIGINS`,
   - maps the stable Clerk user id (the `sub` claim, e.g. `user_2abc…`) onto a local Django `User` via `get_or_create(username=sub)` — first call auto-provisions the row; all existing per-user ownership logic works unchanged.
4. Object-level ownership is enforced by the custom **`IsOwner`** permission class (`rag/permissions.py`): allows only if `obj.owner == request.user` (or `obj.conversation.owner == request.user` for messages).

Configuration: set `CLERK_ISSUER` (e.g. `https://your-app.clerk.accounts.dev`) or `CLERK_PUBLISHABLE_KEY` in root `.env`. If neither is set, settings falls back to reading the *public* publishable key from `frontend/.env.local` (dev convenience — the secret key is never touched).

### 4.7 Document Ingestion Pipeline

Triggered by upload; executed asynchronously by Celery.

```mermaid
flowchart TD
    U["Upload (multipart)"] --> D["Document(status=pending)"]
    D --> T["ingest_document_task.delay(id)"]
    T --> P["worker: status=processing (row-locked)"]
    P --> E["[EXTRACT]<br/>PyMuPDF page-by-page (pdf)<br/>UTF-8 read (txt/md)"]
    P --> C["[CHUNK]<br/>recursive splitter<br/>500 chars / 50 overlap / min 200"]
    P --> M["[EMBED]<br/>SentenceTransformer e5-large<br/>batch size 32"]
    P --> I["[INSERT]<br/>bulk_create batches of 500<br/>into pgvector"]
    E --> R
    C --> R
    M --> R
    I --> R["chunk_count saved → status=ready"]
    P -. "on exception" .-> X["status=error + message<br/>task retried w/ exponential backoff"]
```

Key functions (`rag/services/ingestion.py`):

- **`extract_text(file_path, file_type)`** — PDFs opened with **PyMuPDF (`fitz`)**, text pulled page-by-page in plain-text mode, pages joined with `\n\n`, NUL bytes stripped; txt/md read as UTF-8. Returns empty string guard → document marked ERROR ("no extractable text").
- **`generate_embeddings(texts)`** — batches of `EMBEDDING_BATCH_SIZE` (32), `SentenceTransformer.encode(..., convert_to_numpy=True)`, stacked with `np.vstack`.
- **`ingest_document(document_id)`** — orchestrates everything with verbose `[EXTRACT]/[CHUNK]/[EMBED]/[INSERT]/[INGEST]` timing logs.

### 4.8 Chunking Strategies

Selected by `USE_LLM_CHUNKING` (default **false**).

#### A. Structure-aware recursive splitter (default) — `chunk_text()`

Target **500 chars**, overlap **50**, minimum **200**, hard max **2000**:

1. **Section split** — regex detects headers: Roman numerals (`I.`–`X.`), decimal numbering (`1.`), letter prefixes (`A.`), Markdown `#`–`####`, and the literal `BULLETIN OFFICIEL`; headers stay attached to their following body.
2. **Recursive split** within sections: paragraphs (`\n\s*\n`) → sentences (French-aware regex splitting after `.!?;:` before uppercase/digit/quote/guillemet «) → whitespace → last-resort character cut.
3. **Merge** small fragments up to CHUNK_SIZE.
4. **Overlap**: prepend ~50 chars (snapped to word boundary) of the previous chunk's tail onto each next chunk.
5. Drop chunks < 200 chars (keep first chunk if everything gets filtered).
6. Assign sequential `position`.

#### B. LLM-assisted chunking (optional) — `llm_chunk_text()`

Paragraphs are grouped into ~2000-char batches and sent to Ollama with a prompt requesting a JSON array of self-contained chunks (200–2000 chars). Response parsed via regex; undersized chunks merged, oversized split at sentence boundaries; falls back to fixed-size chunking per batch on API/parse failure.

### 4.9 Embeddings

- Model: **`intfloat/multilingual-e5-large`** (1024 dimensions), loaded once per process and cached (module-level singleton in retrieval; fresh load in ingestion).
- Hardware: CUDA automatically if available, else CPU.
- Stored in Postgres via pgvector; queried with cosine distance over the HNSW index.

### 4.10 Retrieval Engine (Hybrid)

Entry point: `retrieve_relevant_chunks(question, user_id, top_k)` in `rag/services/retrieval.py`. Pipeline:

```mermaid
flowchart TD
    Q["question"] --> S1["1. Broad-vs-narrow detection (_is_broad_query)<br/>bilingual keyword list (~30 terms)<br/>broad → bigger pools (16/16, final_k=10)<br/>narrow → (12/12, final_k=4)"]
    S1 --> S2["2. Query expansion (default OFF)<br/>Ollama paraphrases ×3, embeddings averaged<br/>LRU cache (128)"]
    S2 --> S3["3. Embed query (multilingual-e5-large)"]
    S3 --> VEC["4a. Vector search<br/>pgvector CosineDistance, HNSW-accelerated<br/>owner + status='ready' filter, score = 1 − distance<br/>(VECTOR_TOP_K = 12)"]
    S3 --> BM25["4b. BM25 search<br/>ts_rank(text_search, websearch_to_tsquery('simple', q))<br/>websearch syntax: safe on untrusted input<br/>(BM25_TOP_K = 12)"]
    VEC -- "hybrid mode:<br/>concurrent (ThreadPoolExecutor)" --> RRF
    BM25 --> RRF["5. Reciprocal Rank Fusion<br/>score += 1/(RRF_K=60 + rank) per list<br/>keep top final_k"]
    RRF --> CE["6. Cross-encoder rerank (ON)<br/>ms-marco-MiniLM-L-6-v2 scores (question, chunk) pairs<br/>keep top 8 (10 for broad queries)"]
    CE --> TH["7. Threshold filter — stage-dependent:<br/>reranked → RERANK_THRESHOLD · hybrid unranked → RRF_THRESHOLD<br/>pure vector → SIMILARITY_THRESHOLD (cosine ≥ 0.3) · pure bm25 → rank cutoff<br/>(active thresholds currently 0.0 = filtering disabled)"]
```

Ownership isolation is enforced inside **both** searches (`owner_id` filter) — a user can never retrieve chunks from another user's documents.

`RETRIEVAL_MODE` supports `hybrid` (default), `vector`, or `bm25`.

### 4.11 Answer Generation & Prompting

`rag/services/generation.py`:

- **`assemble_prompt(question, context_chunks)`** builds a heavily engineered prompt:
  - Context block formatted as `[Source N] (title, position p): \ntext`;
  - Rules: cite inline as `[Source N]`; answer **only** from context; never claim completeness; give exact figures/lists verbatim; no hedging; output Markdown; **answer in the question's language** (guardrails partially written in French to reinforce it with the model).
- **`query_ollama_streaming(prompt)`** POSTs to Ollama `/api/generate` with `stream: true` and `keep_alive` (30 m — keeps the model warm between questions), timeouts `(connect=10 s, read=300 s)`, yielding one token per JSON line.
- **`generate_answer(question, user_id)`** = retrieve → assemble → stream; yields `(token, sources)` tuples. If zero sources retrieved, it short-circuits with a single-token *"I don't have enough information…"* answer instead of letting the LLM hallucinate.

Model: **`llama3.2:3b`** served locally by Ollama at `http://localhost:11434`.

### 4.12 SSE Streaming Protocol

`QueryView` wraps the generator in a `StreamingHttpResponse` with `content_type="text/event-stream"` plus `Cache-Control: no-cache` and `X-Accel-Buffering: no` (disables proxy buffering).

Event grammar sent to the client:

```
event: token
data: {"text": "<incremental token>"}

event: done
data: {"sources": [{"document": "...", "excerpt": "...", "score": 0.87}, ...]}

event: error
data: {"error": "..."}
```

Order matters: all `token` events stream first; the assistant `Message` row (with sources JSON) is persisted just before `done` is emitted, so a page reload shows the complete message with citations.

### 4.13 Celery Tasks

Single real task — `ingest_document_task(document_id)` in `rag/tasks.py`:

- Decorated with `bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=600, retry_jitter=True, max_retries=5` → bounded exponential backoff with jitter.
- Sets `status=processing` inside `transaction.atomic()` + `select_for_update()` (row lock prevents double-processing).
- Any exception marks the document `error` with the exception string, then re-raises to trigger the retry chain.
- Broker/backend: Redis db 0; threaded worker pool; JSON serialization.

(`config/celery.py` also defines a boilerplate `debug_task`.)

### 4.14 Permissions, Serializers & Admin

- **Serializers** (`rag/serializers.py`): `DocumentSerializer` (only `file` writable; metadata computed server-side), lighter `DocumentListSerializer`, `ChunkSerializer`, read-only `MessageSerializer`, `ConversationSerializer` (+computed `message_count`), `ConversationDetailSerializer` (nested messages), and `QueryRequestSerializer` validating `question` (trim, ≤2000 chars).
- **Admin** (`rag/admin.py`): `DocumentAdmin` (list filters on status/file_type, search, readonly timestamps, tabular `ChunkInline`), `ConversationAdmin`, `MessageAdmin` with a 100-char content preview — handy for inspecting ingestion results without SQL.

---

## 5. Frontend

### 5.1 Tech Stack

| Concern | Choice |
|---|---|
| Framework | Next.js **15.3** (App Router), React **19**, TypeScript strict; Turbopack in dev |
| Auth | **Clerk** (`@clerk/nextjs` + `@clerk/ui` with the shadcn theme) |
| Server-state | **TanStack Query v5** (no Redux/Zustand anywhere) |
| UI kit | **shadcn/ui** "new-york" style over the unified **radix-ui** package (barrel-optimized), lucide-react icons |
| Styling | **Tailwind CSS v4** (CSS-first config, no `tailwind.config.*`), tw-animate-css |
| Markdown | react-markdown + remark-gfm + rehype-highlight — **lazy-loaded** (see §5.8) |
| UX | sonner toasts, next-themes (light/dark/system), class-variance-authority + clsx + tailwind-merge |
| Streaming | hand-rolled SSE parser over `fetch` (no `ai` SDK, no WebSocket) |

### 5.2 Routes & Pages

| Route | File | Behavior |
|---|---|---|
| `/` | `src/app/page.tsx` | Home; redirects to `/login` if unauthenticated, else renders the workspace with an empty state ("No conversation selected"). |
| `/login` | `src/app/login/page.tsx` | Branded card wrapping Clerk's `<SignIn />`; redirects to `/` when signed in. |
| `/sign-in/[[...sign-in]]`, `/sign-up/[[...sign-up]]` | Clerk catch-all pages | Scaffolded by `clerk init`; host Clerk's full-screen flows. |
| `/chat` | `src/app/chat/page.tsx` | Workspace shell + empty chat state. |
| `/chat/[conversationId]` | `src/app/chat/[conversationId]/page.tsx` | Chat view for a conversation (unwraps async params via React 19 `use()`). |
| `/library` | `src/app/library/page.tsx` | Document library: upload dropzone, grid/list of cards with lazy thumbnails, status badges, detail drawer. |
| `/documents/[id]` | `src/app/documents/[id]/page.tsx` | Full-screen viewer: fetches metadata + raw file **in parallel** with Bearer auth; renders **PDF via blob URL in `<iframe>`**, **Markdown via lazy react-markdown**, **TXT via `<pre>`**; header with back button, file type badge, download link. |

`src/middleware.ts` uses `clerkMiddleware()` (`@clerk/nextjs/server`) and matches all non-static routes plus `/__clerk/:path*` (required for Clerk's handshake). Unauthenticated users hitting app pages are redirected to `/login` client-side via the auth adapter / `useRequireAuth`.

### 5.3 Component Tree

```mermaid
flowchart TD
    RL["RootLayout<br/>fonts: Inter · Source Serif 4 · Geist Mono<br/>ClerkProvider (shadcn theme) · Toaster"]
    RL --> PR["Providers<br/>QueryClient (staleTime 30s) · ThemeProvider · AuthProvider"]
    PR --> SH["AppShell (app-shell.tsx)<br/>floating card layout, gradient orbs"]

    SH --> NR["NavRail (nav-rail.tsx)<br/>icon rail: chat · library · theme cycle"]
    SH --> SB["Sidebar (conversation-list.tsx)<br/>brand header · New Chat pill · gradient avatar + logout<br/>ScrollArea conversation list (active highlight, delete w/ confirm)"]
    SH --> PG["page content: ChatView / Library / empty state"]

    PG --> CV["ChatView (chat-view.tsx)"]
    CV --> MB["MessageBubble[]<br/>user → purple pill · assistant → markdown (lazy-loaded, GFM + code highlight)<br/>hover copy · inline [Source N] chips · typing dots while streaming"]
    CV --> CTV["CitationViewer (lazy-loaded drawer)<br/>source pill → exact chunk, highlighted & scrolled to<br/>legacy messages fall back to stored excerpt"]
    CV --> SRC["SourcesBlock<br/>collapsible 'N sources' pill → cards with document,<br/>excerpt (3-line clamp), relevance score"]
    CV --> CI["ChatInput<br/>auto-growing textarea (max 150px)<br/>Enter=send / Shift+Enter=newline · circular send button"]

    PG --> LP["Library page (library/page.tsx)"]
    LP --> UD["UploadDropzone<br/>drag-and-drop pdf/txt/md ≤20MB, multi-file"]
    LP --> DL["DocumentList → DocumentCard[]<br/>lazy raster thumbnails or text snippets<br/>StatusBadge (pending/processing/ready/error) · chunk count · detail drawer"]
```

Plus 13 stock shadcn primitives under `src/components/ui/` (alert-dialog, avatar, badge, button, card, dialog, dropdown-menu, input, scroll-area, separator, sonner, textarea, tooltip).

### 5.4 API Client Layer (`lib/api.ts` + `lib/auth.ts`)

- Base URL: `process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api"`. The browser calls Django directly (no Next.js proxy).
- **Token bridge** (`lib/auth.ts`): `setTokenGetter`/`clearTokenGetter`/`getAccessToken()`. The Clerk auth adapter registers `clerk.session.getToken()` as the getter; the API layer stays Clerk-agnostic.
- **`doFetch()`**: awaits `getAccessToken()` and attaches `Authorization: Bearer <token>` (single attempt — no refresh dance; Clerk manages session lifetime). A missing token or a 401 raises `SessionExpiredError`, which callers surface by redirecting to `/login`.
- **`apiStream()`**: plain `fetch` POST with `{question}`, then manually reads `res.body.getReader()` with `TextDecoder`, parsing the SSE grammar line-by-line (`event:` + `data:` pairs) and dispatching `onToken` / `onDone(sources)` / `onError` callbacks. Manual reading is required because `EventSource` can't POST.

Endpoints consumed: conversations list/create/delete, messages list, query (SSE), documents list/upload/delete/detail/chunks, and raw file/thumbnail fetches (viewer, library thumbnails, downloads).

### 5.5 Hooks & State Management

Three idiomatic layers, no external client-state library:

1. **Server cache — TanStack Query v5**
   - `use-conversations.ts`: `useConversations`, `useCreateConversation`, `useDeleteConversation` (invalidate `["conversations"]`), `useMessages(id)` (`["messages", id]`).
   - `use-documents.ts`: `useDocuments` with **adaptive polling — refetch every 3 s while any document is pending/processing**, stops otherwise; `useUploadDocument` (multipart), `useDeleteDocument`.
2. **Global session** — `AuthProvider` context (`user: {id, username}`, `isAuthenticated`, `isLoading`, `login`, `logout`) — a thin **adapter over Clerk** (`useUser`/`useAuth`/`useClerk`) that preserves this original hook contract, so feature components need no Clerk imports. `login()` routes to `/login`; username falls back to firstName → email local-part → `"you"` for the avatar initial.
3. **Local UI state** — `useState`/`useRef` per component (streaming buffer, panel visibility, form fields, dialog targets).

### 5.6 Streaming on the Client (`use-query-stream.ts`)

Wraps `apiStream` into `{ streaming, query(question), stop(), reset() }`:

- Accumulates tokens into a `StreamingMessage { content, sources, isStreaming }`.
- `ChatView` merges persisted messages with the live streaming message and smooth-scrolls to bottom on updates.
- An `AbortController` ref powers `stop()` to discard further tokens.

### 5.7 Styling & Theming

- Tailwind v4 CSS-first: theme lives entirely in `src/app/globals.css` (`@import "tailwindcss"`, `@import "tw-animate-css"`, `@custom-variant dark`, `@theme inline` mapping).
- Custom oklch palette (**"Nebula"** purple gradient theme): deep violet surfaces in dark mode, soft lavender light mode, gradient accents (`accent-grad-*` utilities) on brand elements, ambient orb glows behind panels; bespoke tokens like `--source-pill-*`, `--status-{ready,processing,error}`, `--user-bubble*`.
- Typography: Inter (UI), Source Serif 4 (markdown prose), Geist Mono; thin custom scrollbars.
- Hand-written `.prose` styles (striped tables, blockquotes, inline-code chips) and GitHub-inspired `.hljs` highlighting for light/dark; keyframes for fade-in / slide-up / pulse-dot / slow orb drift.

### 5.8 Rendering & Bundle Strategy

Route bundles are kept deliberately lean — heavy dependencies load only when needed:

| Technique | Detail |
|---|---|
| Lazy markdown stack | `react-markdown + remark-gfm + rehype-highlight` (~312 KB with highlight.js's common language set) lives in `components/markdown.tsx` and is loaded via `next/dynamic({ ssr: false })` from message bubbles and the document viewer → ships as an **async chunk**, not part of any route's First Load JS |
| Interaction-only drawers | `CitationViewer` dynamic-imported inside `message-bubble`; document detail drawer likewise |
| Barrel optimization | `experimental.optimizePackageImports: ["radix-ui", "lucide-react"]` rewrites namespace barrel imports to per-primitive modules |
| Parallel data fetching | `/documents/[id]` fetches metadata + file concurrently (`Promise.all`) — one API round-trip off first paint |
| Turbopack dev | `next dev --turbopack` for faster cold compiles |
| Bundle analysis | `ANALYZE=true npm run build` emits treemap reports to `.next/analyze/` |

Result: `/chat` first-load **305 kB → 213 kB** (−30%), `/documents/[id]` **198 kB → 155 kB** (−22%).

---

## 6. Infrastructure & Deployment

### `docker-compose.yml` — five services

| Service | Image | Notes |
|---|---|---|
| `db` | `pgvector/pgvector:pg16` | Postgres 16 with pgvector; healthcheck `pg_isready`; volume `postgres_data`; port 5432 |
| `redis` | `redis:7-alpine` | broker/result backend; healthcheck `redis-cli ping`; port 6379 |
| `backend` | build `./backend` | runs `migrate` then `runserver 0.0.0.0:8000`; code bind-mounted; shared `media_data` volume; waits on db+redis healthy |
| `celery_worker` | build `./backend` | `celery -A config worker -l info`; shares code + media volumes |
| `celery_beat` | build `./backend` | `celery -A config beat -l info` (scheduler present though no periodic tasks are defined yet) |

Named volumes: `postgres_data`, `media_data`. Env comes from the root `.env`.

### `backend/Dockerfile`

Single-stage `python:3.11-slim`; installs `build-essential` for native wheels (psycopg2 / sentence-transformers deps); copies requirements, pip-installs, copies code; exposes 8000; CMD runs the Django dev server.

---

## 7. Environment Variables Reference

From `.env.example` (all optional — every value has a code default):

```env
# Django
# Local dev: DEBUG=True (placeholder secret auto-used if left blank).
# Production (DEBUG=False): a real DJANGO_SECRET_KEY is REQUIRED and
# ALLOWED_HOSTS must not contain '*'.
DJANGO_SECRET_KEY=your-secret-key-change-in-production
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# Database
POSTGRES_DB=rag_demo
POSTGRES_USER=rag_user
POSTGRES_PASSWORD=rag_password
POSTGRES_HOST=db            # "db" under Docker, "localhost" when running bare
POSTGRES_PORT=5432

# Redis
REDIS_URL=redis://redis:6379/0

# CORS
CORS_ALLOWED_ORIGINS=http://localhost:3000

# RAG core
EMBEDDING_MODEL=intfloat/multilingual-e5-large
CHUNK_SIZE=500
CHUNK_OVERLAP=50
USE_LLM_CHUNKING=false
EMBEDDING_BATCH_SIZE=32
BULK_CREATE_BATCH_SIZE=500
TOP_K=4
SIMILARITY_THRESHOLD=0.3
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2:3b
OLLAMA_GENERATION_TIMEOUT=300
OLLAMA_KEEP_ALIVE=30m

# Hybrid retrieval
RETRIEVAL_MODE=hybrid       # hybrid | vector | bm25
VECTOR_TOP_K=12
BM25_TOP_K=12
RRF_K=60
RRF_THRESHOLD=0.0
RERANK_THRESHOLD=0.0

# Uploads
MAX_FILE_SIZE_MB=20

# Clerk (backend verification)
CLERK_ISSUER=                 # e.g. https://your-app.clerk.accounts.dev
CLERK_PUBLISHABLE_KEY=        # optional fallback; issuer derived from it
                              # (dev: auto-read from frontend/.env.local if unset)
```

Frontend `.env.local`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_test_…   # written by `clerk init`
CLERK_SECRET_KEY=sk_test_…                    # server-side only
```

---

## 8. RAG Tunables Reference

Centralized in `rag/services/config.py` with safe defaults:

| Setting | Default | Meaning |
|---|---|---|
| `EMBEDDING_MODEL` | `intfloat/multilingual-e5-large` | SentenceTransformer checkpoint |
| `EMBEDDING_DIMENSION` | 1024 | must match `VectorField` + HNSW index |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 500 / 50 | target chunk length / overlap chars |
| `CHUNK_MIN_SIZE` / `CHUNK_MAX_SIZE` | 200 / 2000 | filter bounds (config-only) |
| `USE_LLM_CHUNKING` | False | switch to Ollama-based chunker |
| `EMBEDDING_BATCH_SIZE` | 32 | encode batch size |
| `BULK_CREATE_BATCH_SIZE` | 500 | DB insert batch |
| `RETRIEVAL_MODE` | `hybrid` | `hybrid` / `vector` / `bm25` |
| `TOP_K` | 4 | final chunks fed to the LLM |
| `VECTOR_TOP_K` / `BM25_TOP_K` | 12 / 12 | per-search candidate pools (+4 each for broad queries) |
| `RRF_K` | 60 | Reciprocal Rank Fusion constant |
| `RRF_THRESHOLD` / `RERANK_THRESHOLD` | 0.013 / −2.0 | post-fusion / post-rerank cutoffs — calibrated (see below) |
| `SIMILARITY_THRESHOLD` | 0.3 | cosine cutoff in pure-vector mode |
| `ENABLE_RERANKING` | True | cross-encoder stage toggle |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | reranker checkpoint |
| `RERANK_TOP_K` | 8 | kept after rerank (10 for broad) |
| `BROAD_QUERY_TOP_K` / `BROAD_QUERY_RERANK_TOP_K` | 10 / 10 | config-only broad-query overrides |
| `ENABLE_QUERY_EXPANSION` / `QUERY_EXPANSION_COUNT` | False / 3 | LLM paraphrase expansion |
| `BROAD_QUERY_KEYWORDS` | ~30 bilingual terms | broad-query detector list |
| `BM25_LANGUAGE` | `"simple"` (hardcoded) | tsvector/tsquery language config — deliberately **not** an env setting: the generated column is fixed by migration 0008 and cannot be ALTERed, so a runtime setting could silently drift from the schema. Changing it requires a new migration + this constant together. |

**Threshold calibration:** `RRF_THRESHOLD=0.013` and `RERANK_THRESHOLD=-2.0` are midpoints between the irrelevant-max and relevant-min score distributions observed over 12 relevant + 12 irrelevant probe questions through the full hybrid pipeline (methodology + reproduction: comments in `rag/services/config.py`, script at `scripts/calibrate_thresholds.py`) — chosen conservatively so obvious noise is filtered without risking true positives.
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | `http://localhost:11434` / `llama3.2:3b` | generation endpoint |
| `OLLAMA_GENERATION_TIMEOUT` / `OLLAMA_KEEP_ALIVE` | 300 s / `"30m"` | request timeout / model residency |
| `MAX_FILE_SIZE_MB` / `ALLOWED_FILE_TYPES` | 20 / pdf, txt, md | upload limits |

---

## 9. Utility Scripts

Repo-root helpers (run with the project venv):

| Script | Purpose |
|---|---|
| `benchmark_ingestion.py` | Offline benchmark of Phase-1 ingestion (extract → chunk → embed) against a large thesis PDF; no DB writes — prints per-stage timings and totals. |
| `test_pipeline.py` | End-to-end pipeline smoke test. |
| `create_sample_pdf.py` | Generates `sample.pdf` fixtures used for testing uploads. |
| `rag_skeleton.py` | Original single-file prototype of the whole RAG loop (kept for reference; paired with `requirements-skeleton.txt`). |
| `backend/reindex.py` | Maintenance script: re-extracts, deletes old chunks, re-chunks with current parameters (prints avg/min/max/median sizes), re-embeds, bulk-inserts, updates counts for every `ready` document — across **all owners by default**, or a single user via `--owner-id <id>`; ends with a scope-aware verification pass. Used to migrate existing documents after tuning chunking settings. |

Design/spec documents also live at the root: `BACKEND_ARCHITECTURE.md`, `conception-local-rag-assistant.md`, `CDC_RAG_Django_NextJS.md`, `PROGRESS.md`.

---

## 10. Running the App

### Prerequisites
- Docker + Docker Compose, **or** Python 3.11+, Node.js, PostgreSQL 16 with pgvector, Redis 7
- **Ollama** installed with the model pulled: `ollama pull llama3.2:3b`
- A **Clerk** account; a dev instance with its publishable/secret keys in `frontend/.env.local` (created automatically by `clerk init`)

### Option A — Docker Compose

```bash
cp .env.example .env          # adjust if needed
docker compose up --build
```

This starts db, redis, backend (auto-migrates), celery worker, and beat.

### Option B — Manual dev setup

```bash
# infrastructure only
docker compose up db redis

# backend
cd backend
python -m venv ../venv && ../venv/Scripts/activate   # Windows
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver            # :8000
celery -A config worker -l info       # separate terminal

# frontend
cd frontend
npm install
npm run dev                           # :3000 (turbopack)
```

> Local dev requires `DEBUG=True` in root `.env` (the `.env.example` template ships with it). With `DEBUG=False` the server enforces production checks: real secret key, explicit hosts, SSL/secure cookies.

Then:
1. Start the frontend and open `http://localhost:3000` — you'll be redirected to `/login`.
2. **Sign up through Clerk** (first run). On your first API call, Django auto-provisions a local user from your Clerk id.
3. Upload documents, wait for `ready` status, and start asking questions.
4. Optional API explorer: `http://localhost:8000/api/docs/` (Swagger) or `/api/redoc/`.

> Note: embedding/reranker models download from Hugging Face on first run (~2 GB total) and are cached afterwards.

---

## 11. End-to-End Data Flows

### Upload → Searchable document

```mermaid
flowchart LR
    A["Browser dropzone"] -- "multipart POST /api/documents/" --> B["validate ext + size"]
    B --> C["Document(pending) saved"]
    C --> D["ingest_document_task.delay()"]
    D --> E["worker: processing"]
    E --> F["extract (PyMuPDF)"]
    F --> G["chunk (500/50)"]
    G --> H["embed (e5-large ×32)"]
    H --> I["bulk insert chunks (vectors + token counts)"]
    I --> J["chunk_count set → ready"]
    A -. "frontend polls GET /api/documents/<br/>every 3 s until status leaves pending/processing" .-> J
```

### Question → Cited answer

```mermaid
flowchart TD
    A["ChatInput submit"] --> B["POST /api/conversations/{id}/query/ {question}"]
    B --> C["user Message persisted"]
    C --> D["retrieve_relevant_chunks():<br/>broad/narrow detect → embed query"]
    D --> E["vector ∥ bm25 concurrent<br/>→ RRF fuse → cross-encoder rerank → threshold"]
    E --> F{"zero hits?"}
    F -- "yes" --> G["fallback 'not enough information' token"]
    F -- "no" --> H["assemble_prompt([Source N] blocks)<br/>→ Ollama stream"]
    H --> I["SSE: token… token…<br/>persist assistant Message (+sources JSON) → done {sources}"]
    I --> J["UI: markdown bubble renders live;<br/>SourcesBlock expands citations"]
    G --> J
```

---

## 12. Design Notes, Gaps & Known Limitations

Honest observations useful for future development:

1. **Hardcoded vs configured limits** — the upload view enforces its own extension set and 20 MB cap rather than reading `ALLOWED_FILE_TYPES` / `MAX_FILE_SIZE_MB` from settings.
2. **Dev server in Docker** — the Dockerfile/compose run `manage.py runserver`; gunicorn/uvicorn are in requirements but unused. No non-root user, no collectstatic step.
3. **Unused dependencies** — `dj-database-url`, `gunicorn`, `uvicorn` declared but not referenced.
4. **`reindex.py` hardcodes `owner_id=1`** — fine for single-user dev, not multi-user tooling.
5. **tsvector language fixed at DB level** (`simple` via migration 0008) and `BM25_LANGUAGE` in `rag/services/config.py` is a **hardcoded constant**, not a setting — deliberately, since generated columns can't be ALTERed and a runtime setting could silently drift from the schema. Per-language configs require a new migration recreating the column + GIN index together with the constant change.
6. **Thresholds are calibrated, not disabled** — `RRF_THRESHOLD=0.013` / `RERANK_THRESHOLD=-2.0` sit between measured relevant/irrelevant score distributions (`scripts/calibrate_thresholds.py`); re-run calibration after major corpus changes.
7. **Query expansion off by default** — adds latency (extra LLM calls); left as an opt-in experiment.
8. **Frontend niceties missing** — no message edit/regenerate, no pagination controls (only first page `results` used), API base URL fallback duplicated across a few files.
9. **Beat without periodic tasks** — the scheduler service runs although nothing is scheduled yet (ready for future cleanup/summary jobs).
10. **Security defaults are now fail-safe** — `DEBUG` defaults to False; production startup refuses placeholder secrets, wildcard hosts, and runs without SSL/secure-cookie flags. Media is never served by Django. Remaining dev-grade aspects: local dev uses an insecure fallback secret when `DEBUG=True`, and Docker still runs `runserver`.
11. **Legacy JWT endpoints remain** — `/api/auth/login|refresh|logout` still work via the SimpleJWT fallback authenticator but are unused; remove them once no tooling depends on them.
12. **Existing local users orphaned by Clerk switch** — rows in `auth_user` created before the Clerk migration don't match any Clerk `sub`; new accounts are provisioned on first Clerk-authenticated request.

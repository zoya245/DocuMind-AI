# RAG Assistant — Complete Application Documentation

A production-style, fully local **Retrieval-Augmented Generation (RAG)** application: users upload documents (PDF/TXT/MD), the system ingests them into a vector database, and then answers questions **grounded in those documents** with inline citations — entirely offline via local ML models and a local LLM.

| | |
|---|---|
| **Backend** | Django 5 + DRF + JWT + PostgreSQL/pgvector + Redis/Celery |
| **Frontend** | Next.js 15 (App Router) + React 19 + Tailwind v4 + shadcn/ui |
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
   - 4.6 [Authentication Flow](#46-authentication-flow-jwt)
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

1. **Sign in** with username/password (JWT).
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

```
┌──────────────────────────────────────────────────────────────────────────┐
│                              BROWSER                                     │
│  Next.js 15 SPA (React 19)                                               │
│  ├── Sidebar (conversations)   ├── Chat (SSE stream)   └── Docs panel    │
└───────┬──────────────────────────┬───────────────────────────┬───────────┘
        │ REST (JSON, JWT)         │ POST /query (SSE stream)  │ GET media
        ▼                          ▼                           ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                     DJANGO BACKEND  (:8000)                              │
│                                                                          │
│  DRF Views ──► Services layer                                            │
│  ├── Auth (SimpleJWT)          ├── ingestion.py  (extract/embed/store)   │
│  ├── Documents CRUD            ├── chunking.py   (recursive / LLM)       │
│  ├── Conversations CRUD        ├── retrieval.py  (hybrid engine)         │
│  └── QueryView (SSE)  ───────► └── generation.py (Ollama streaming)      │
│            │                                                             │
│            │ .delay()                                                    │
└────────────┼─────────────────────────────────────────────────────────────┘
             ▼
┌─────────────────────┐     ┌──────────────────────────────────────────┐
│  REDIS 7 (:6379)    │◄────│  CELERY WORKER (thread pool)             │
│  broker + results   │     │  ingest_document_task                    │
└─────────────────────┘     │  extract → chunk → embed → insert        │
                            └───────────────┬──────────────────────────┘
                                            ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  POSTGRESQL 16 + pgvector  (:5432)                                       │
│  rag_document · rag_chunk (vector(1024) + HNSW idx + tsvector GIN idx)   │
│  rag_conversation · rag_message                                          │
└──────────────────────────────────────────────────────────────────────────┘

Local ML models (loaded once, cached in-process):
  • intfloat/multilingual-e5-large      → embeddings (1024-dim)
  • cross-encoder/ms-marco-MiniLM-L-6-v2→ reranking
  • Ollama llama3.2:3b (:11434)         → answer generation (streaming)
```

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
│   │   ├── migrations/          # 0001–0004 (incl. HNSW + tsvector indexes)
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
│       ├── app/                 # routes: /, /login, /[conversationId], /documents/[id]
│       ├── components/          # workspace shell, chat, documents, sidebar, ui/
│       ├── hooks/               # use-conversations, use-documents, use-query-stream
│       ├── lib/                 # api.ts, auth.ts, utils.ts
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

**DRF:** `JWTAuthentication` default, `IsAuthenticated` default permission, page pagination (`PAGE_SIZE=20`), drf-spectacular schema.

**SimpleJWT:** access token **15 min**, refresh **7 days**, refresh rotation enabled, no blacklist.

**CORS:** `CORS_ALLOWED_ORIGINS` from env (default `http://localhost:3000`).

**Media:** stored under `media/`, served by Django in `DEBUG` mode at `/media/...`.

All RAG-specific values are read in `rag/services/config.py` through `getattr(settings, ..., fallback)` so every knob has a safe default — see §8 for the complete table.

### 4.3 Database Models

Four models (`rag/models.py`):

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
| `0001_initial` | All four tables (generated on Django 5.2.17). |
| `0002_add_embedding_hnsw_index` | Raw SQL: **HNSW index** on `embedding` with cosine ops (`rag_chunk_embedding_hnsw`) → fast approximate nearest-neighbor search. |
| `0003_add_text_search_tsvector` | Raw SQL: generated `text_search tsvector` column + **GIN index** (`rag_chunk_text_search_gin`) enabling BM25-style full-text ranking. Initially English config. |
| `0004_fix_bm25_french_language` | Drops & recreates the tsvector with `'french'` config (Postgres can't ALTER generated columns) since the corpus is largely French. |

### 4.5 API Reference

Root URLconf mounts: `admin/`, `api/` (app routes), `api/schema/`, `api/docs/` (Swagger UI), `api/redoc/` (ReDoc), and `media/` in DEBUG.

All endpoints below are prefixed with `/api/`. Everything except `auth/*` requires a Bearer JWT and is filtered to objects owned by the requesting user.

| Method | Endpoint | View | Description |
|---|---|---|---|
| POST | `/api/auth/login/` | `LoginView` | `{username, password}` → `{access, refresh, user:{id, username}}` |
| POST | `/api/auth/refresh/` | `TokenRefreshView` | `{refresh}` → new `{access}` |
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

### 4.6 Authentication Flow (JWT)

1. Client POSTs credentials to `/api/auth/login/` → receives short-lived **access** (15 min) + long-lived **refresh** (7 d).
2. Every subsequent request carries `Authorization: Bearer <access>`.
3. On expiry, the client transparently POSTs the refresh token to `/api/auth/refresh/` (rotation enabled → new refresh issued too).
4. Object-level ownership is enforced by the custom **`IsOwner`** permission class (`rag/permissions.py`): allows only if `obj.owner == request.user` (or `obj.conversation.owner == request.user` for messages).

### 4.7 Document Ingestion Pipeline

Triggered by upload; executed asynchronously by Celery.

```
Upload (multipart) ──► Document(status=pending) ──► ingest_document_task.delay(id)
                                                            │ (worker)
                                                            ▼
                                              status=processing (row-locked)
                                                            │
   ┌────────────────────────────────────────────────────────┤
   ▼                    ▼                     ▼              ▼
[EXTRACT]           [CHUNK]               [EMBED]        [INSERT]
PyMuPDF page-       recursive splitter    SentenceTrans- bulk_create
by-page get_text    500 chars / 50        former e5      batches of 500
(pdf) or UTF-8      overlap / min 200     large, batch   into pgvector
read (txt/md)                             size 32
   └────────────────────────────────────────────────────────┘
                                                            ▼
                                        chunk_count saved, status=ready
                                        (on exception: status=error + message,
                                         task retried w/ exponential backoff)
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

```
question
   │
   ├─ 1. Broad-vs-narrow detection (_is_broad_query)
   │      bilingual keyword list (~30 terms: résumé, synthèse, summary,
   │      overview, tous…) → broad queries get bigger candidate pools
   │      (16/16 candidates, final_k=10) vs narrow (12/12, final_k=4)
   │
   ├─ 2. Query expansion (ENABLE_QUERY_EXPANSION, default OFF)
   │      Ollama paraphrases ×3, embeddings averaged; LRU cache (128)
   │
   ├─ 3. Embed query (multilingual-e5-large)
   │
   ├─ 4. Vector search ── pgvector CosineDistance, HNSW-accelerated,
   │      filtered by owner + status='ready'; score = 1 − distance
   │      (VECTOR_TOP_K = 12)
   ├─ 4'. BM25 search ── raw SQL: ts_rank(text_search,
   │      websearch_to_tsquery('french', q)); websearch syntax chosen
   │      because it's safe on untrusted input (no escaping needed,
   │      supports phrases/OR/-exclusion)  (BM25_TOP_K = 12)
   │      ► in hybrid mode both run concurrently (ThreadPoolExecutor, 2 workers)
   │
   ├─ 5. Reciprocal Rank Fusion: score += 1/(RRF_K=60 + rank) per list;
   │      keep top final_k
   │
   ├─ 6. Cross-encoder rerank (ENABLE_RERANKING, ON):
   │      cross-encoder/ms-marco-MiniLM-L-6-v2 scores (question, chunk)
   │      pairs; keep top 8 (10 for broad queries)
   │
   └─ 7. Threshold filter — stage-dependent semantics:
          reranked → RERANK_THRESHOLD (logits)
          hybrid unranked → RRF_THRESHOLD (fused score)
          pure vector → SIMILARITY_THRESHOLD (cosine ≥ 0.3)
          pure bm25 → rank cutoff only
          (both active thresholds currently 0.0 = filtering disabled)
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
| Framework | Next.js **15.3** (App Router), React **19**, TypeScript strict |
| Server-state | **TanStack Query v5** (no Redux/Zustand anywhere) |
| UI kit | **shadcn/ui** "new-york" style over the unified **radix-ui** package, lucide-react icons |
| Styling | **Tailwind CSS v4** (CSS-first config, no `tailwind.config.*`), tw-animate-css |
| Markdown | react-markdown + remark-gfm + rehype-highlight |
| UX | sonner toasts, next-themes (light/dark/system), class-variance-authority + clsx + tailwind-merge |
| Streaming | hand-rolled SSE parser over `fetch` (no `ai` SDK, no WebSocket) |

### 5.2 Routes & Pages

| Route | File | Behavior |
|---|---|---|
| `/` | `src/app/page.tsx` | Home; redirects to `/login` if unauthenticated, else renders the workspace with an empty state ("No conversation selected"). |
| `/login` | `src/app/login/page.tsx` | Branded sign-in card; redirects to `/` if already signed in. |
| `/[conversationId]` | `src/app/[conversationId]/page.tsx` | Chat view for a conversation (unwraps async params via React 19 `use()`). |
| `/documents/[id]` | `src/app/documents/[id]/page.tsx` | Full-screen viewer: fetches metadata + raw file with Bearer auth; renders **PDF via blob URL in `<iframe>`**, **Markdown via react-markdown**, **TXT via `<pre>`**; header with back button, file type badge, download link. |

`src/middleware.ts` matches all non-static routes but currently passes everything through — auth guarding is done client-side in each page.

### 5.3 Component Tree

```
RootLayout (fonts: Inter, Source Serif 4, Geist Mono; Toaster)
└── Providers (QueryClient staleTime 30s · ThemeProvider · AuthProvider)
    └── WorkspaceLayout
        ├── Sidebar (fixed 288px)  = conversation-list.tsx
        │     brand header · New Chat · theme-cycle button (light→dark→system)
        │     ScrollArea conversation list (active highlight, delete w/ confirm)
        │     footer: avatar initial, username, logout
        ├── {children}  ← page content (ChatView or empty state)
        └── DocumentPanel (collapsible 320px)  = document-panel.tsx
              drag-and-drop dropzone (pdf/txt/md ≤20MB, multi-file)
              document rows: type icon · status dot (pending/processing pulsing/
              ready/error) · chunk count · hover actions View/Download/Delete
              header pulses while any document is processing

ChatView (chat-view.tsx)
├── message list: MessageBubble[]
│     user → right-aligned indigo pill
│     assistant → full-width markdown (GFM + code highlighting),
│                    hover copy-to-clipboard, SourcesBlock after completion,
│                    animated typing dots while streaming
├── SourcesBlock (sources-block.tsx)
│     collapsible "N sources" pill → cards with document name,
│     excerpt (3-line clamp), formatted relevance score
│     (score formatting handles cosine [-1..1] → %, vs raw
│      cross-encoder logits / RRF fused scores)
└── ChatInput (chat-input.tsx)
      auto-growing textarea (max 150px), Enter=send / Shift+Enter=newline,
      circular send button, keyboard-hint footer
```

Plus 13 stock shadcn primitives under `src/components/ui/` (alert-dialog, avatar, badge, button, card, dialog, dropdown-menu, input, scroll-area, separator, sonner, textarea, tooltip).

### 5.4 API Client Layer (`lib/api.ts` + `lib/auth.ts`)

- Base URL: `process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api"`; media base derived by stripping `/api`. The browser calls Django directly (no Next.js proxy — `next.config.ts` is empty).
- **`doFetch()`**: attaches `Authorization: Bearer <access>`; on **401 automatically refreshes once** and retries the original request; if refresh fails → clears tokens and hard-redirects to `/login`.
- **Token store** (`lib/auth.ts`): module-level variables mirrored to `localStorage` (`access_token`, `refresh_token`, `user`); `refreshAccessToken()` uses a **single-flight promise** so concurrent 401s trigger only one refresh call.
- **`apiStream()`**: plain `fetch` POST with `{question}`, then manually reads `res.body.getReader()` with `TextDecoder`, parsing the SSE grammar line-by-line (`event:` + `data:` pairs) and dispatching `onToken` / `onDone(sources)` / `onError` callbacks. Manual reading is required because `EventSource` can't POST.

Endpoints consumed: login, refresh, conversations list/create/delete, messages list, query (SSE), documents list/upload/delete/detail, and raw media fetches (viewer + downloads).

### 5.5 Hooks & State Management

Three idiomatic layers, no external client-state library:

1. **Server cache — TanStack Query v5**
   - `use-conversations.ts`: `useConversations`, `useCreateConversation`, `useDeleteConversation` (invalidate `["conversations"]`), `useMessages(id)` (`["messages", id]`).
   - `use-documents.ts`: `useDocuments` with **adaptive polling — refetch every 3 s while any document is pending/processing**, stops otherwise; `useUploadDocument` (multipart), `useDeleteDocument`.
2. **Global session** — `AuthProvider` context (`user`, `isAuthenticated`, `isLoading`, `login`, `logout`) restoring from localStorage on mount.
3. **Local UI state** — `useState`/`useRef` per component (streaming buffer, panel visibility, form fields, dialog targets).

### 5.6 Streaming on the Client (`use-query-stream.ts`)

Wraps `apiStream` into `{ streaming, query(question), stop(), reset() }`:

- Accumulates tokens into a `StreamingMessage { content, sources, isStreaming }`.
- `ChatView` merges persisted messages with the live streaming message and smooth-scrolls to bottom on updates.
- An `AbortController` ref powers `stop()` to discard further tokens.

### 5.7 Styling & Theming

- Tailwind v4 CSS-first: theme lives entirely in `src/app/globals.css` (`@import "tailwindcss"`, `@custom-variant dark`, `@theme inline` mapping).
- Custom oklch palette ("Slate Research Workspace"): warm-gray hue-70 surfaces + indigo accent; bespoke tokens like `--source-pill-*`, `--status-{ready,processing,error}`, `--user-bubble*`, `--table-*`.
- Typography: Inter (UI), Source Serif 4 (markdown prose), Geist Mono; thin custom scrollbars.
- Hand-written `.prose` styles (striped tables, blockquotes, inline-code chips) and GitHub-inspired `.hljs` highlighting for light/dark; keyframes for fade-in / slide-up / pulse-dot.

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
```

Frontend `.env.local`: `NEXT_PUBLIC_API_URL` (e.g. `http://localhost:8000/api`).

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
| `RRF_THRESHOLD` / `RERANK_THRESHOLD` | 0.0 / 0.0 | post-fusion / post-rerank cutoffs (0 = off) |
| `SIMILARITY_THRESHOLD` | 0.3 | cosine cutoff in pure-vector mode |
| `ENABLE_RERANKING` | True | cross-encoder stage toggle |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | reranker checkpoint |
| `RERANK_TOP_K` | 8 | kept after rerank (10 for broad) |
| `BROAD_QUERY_TOP_K` / `BROAD_QUERY_RERANK_TOP_K` | 10 / 10 | config-only broad-query overrides |
| `ENABLE_QUERY_EXPANSION` / `QUERY_EXPANSION_COUNT` | False / 3 | LLM paraphrase expansion |
| `BROAD_QUERY_KEYWORDS` | ~30 bilingual terms | broad-query detector list |
| `BM25_LANGUAGE` | `"simple"` | tsquery/tsvector language config (language-agnostic; migration 0008) |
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
| `backend/reindex.py` | Maintenance script: bootstraps Django, then for every `ready` document of **hardcoded owner_id=1** — extracts text, deletes old chunks, re-chunks with current parameters (prints avg/min/max/median sizes), re-embeds, bulk-inserts, updates counts; ends with a verification pass. Used to migrate existing documents after tuning chunking settings. |

Design/spec documents also live at the root: `BACKEND_ARCHITECTURE.md`, `conception-local-rag-assistant.md`, `CDC_RAG_Django_NextJS.md`, `PROGRESS.md`.

---

## 10. Running the App

### Prerequisites
- Docker + Docker Compose, **or** Python 3.11+, Node.js, PostgreSQL 16 with pgvector, Redis 7
- **Ollama** installed with the model pulled: `ollama pull llama3.2:3b`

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
npm run dev                           # :3000
```

Then:
1. Create a Django superuser or user (`python manage.py createsuperuser`).
2. Open `http://localhost:3000`, log in, upload documents, wait for `ready` status, and start asking questions.
3. Optional API explorer: `http://localhost:8000/api/docs/` (Swagger) or `/api/redoc/`.

> Note: embedding/reranker models download from Hugging Face on first run (~2 GB total) and are cached afterwards.

---

## 11. End-to-End Data Flows

### Upload → Searchable document

```
Browser dropzone ── multipart POST /api/documents/ ──► validate ext+size
  → Document(pending) saved → ingest_document_task.delay()
  → worker: processing → extract (PyMuPDF) → chunk (500/50) 
  → embed (e5-large ×32) → bulk insert chunks (vectors + token counts)
  → chunk_count set → ready
Frontend polls GET /api/documents/ every 3 s until status leaves pending/processing
```

### Question → Cited answer

```
ChatInput submit → POST /api/conversations/{id}/query/ {question}
  → user Message persisted
  → retrieve_relevant_chunks(): broad/narrow detect → embed query
      → [vector ∥ bm25] concurrent → RRF fuse → cross-encoder rerank → threshold
  → zero hits? → fallback "not enough information" token
  → else assemble_prompt([Source N] blocks) → Ollama stream
  → SSE: token… token… → persist assistant Message(+sources JSON) → done{sources}
  → UI: markdown bubble renders live; SourcesBlock expands citations
```

---

## 12. Design Notes, Gaps & Known Limitations

Honest observations useful for future development:

1. **Hardcoded vs configured limits** — the upload view enforces its own extension set and 20 MB cap rather than reading `ALLOWED_FILE_TYPES` / `MAX_FILE_SIZE_MB` from settings.
2. **Dev server in Docker** — the Dockerfile/compose run `manage.py runserver`; gunicorn/uvicorn are in requirements but unused. No non-root user, no collectstatic step.
3. **Unused dependencies** — `dj-database-url`, `gunicorn`, `uvicorn` declared but not referenced.
4. **`reindex.py` hardcodes `owner_id=1`** — fine for single-user dev, not multi-user tooling.
5. **tsvector language fixed at DB level** (`simple` via migration 0008) while `BM25_LANGUAGE` remains a runtime setting — changing the setting alone won't change the generated column. `simple` was chosen for language-agnostic matching; per-language configs require a new migration plus query-side changes together.
6. **Thresholds effectively disabled** — `RRF_THRESHOLD` and `RERANK_THRESHOLD` are 0.0, so no low-quality chunks get filtered post-fusion/rerank.
7. **Query expansion off by default** — adds latency (extra LLM calls); left as an opt-in experiment.
8. **Frontend niceties missing** — no message edit/regenerate, no pagination controls (only first page `results` used), `middleware.ts` is inert, API base URL fallback duplicated across four files.
9. **Beat without periodic tasks** — the scheduler service runs although nothing is scheduled yet (ready for future cleanup/summary jobs).
10. **Security defaults are dev-grade** — insecure default `SECRET_KEY`, `DEBUG=True`, media served by Django in DEBUG; harden before any real deployment.

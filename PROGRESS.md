# Local RAG Assistant — Progress Checklist

**Project:** RAG Demo (Django + Next.js)
**Started:** ___
**Reference HW:** i5 13th Gen, 16 GB RAM, RTX 3050 (6 GB VRAM)

---

## Phase 0: Walking Skeleton

**Goal:** Prove core RAG pipeline works end-to-end before building infrastructure.
**Duration:** 1-2 days

- [ ] Install dependencies (`sentence-transformers`, `faiss-cpu`, `PyMuPDF`, `requests`)
- [ ] Verify Ollama is running and model is pulled (`ollama pull llama3.2:3b`)
- [ ] Write text extraction (PDF → raw text)
- [ ] Implement chunking (500 chars, 50 overlap — log count + avg size)
- [ ] Generate embeddings (all-MiniLM-L6-v2, CPU-only)
- [ ] Build FAISS index and test top-k retrieval
- [ ] Assemble prompt (system + context + question)
- [ ] Call Ollama API and print streamed answer
- [ ] Display sources (document, position, excerpt)
- [ ] Run end-to-end on sample PDF
- [ ] Test with 3-5 different questions
- [ ] Measure latency (time to first token, full answer)
- [ ] Tune CHUNK_SIZE / OVERLAP / TOP_K values
- [ ] Document optimal parameters and rationale
- [ ] Save `rag_skeleton.py` and `requirements-skeleton.txt`

**Phase 0 Complete:** ___

---

## Phase 1: Project Setup & Scoping

**Goal:** Initialize repos, tooling, and Docker environment.
**Duration:** 2-3 days

### 1.1 Repository & Tooling
- [ ] Create project repo (monorepo or two linked repos)
- [ ] Initialize `.gitignore` (Python, Node.js, env files)
- [ ] Set up Python virtual environment
- [ ] Install linting/formatting (ruff, black, isort)
- [ ] Set up ESLint + Prettier for Next.js

### 1.2 Backend Setup
- [ ] Initialize Django project (`django-admin startproject`)
- [ ] Install Django REST Framework
- [ ] Configure PostgreSQL database connection
- [ ] Set up environment variables (`.env` file)
- [ ] Install Celery + Redis for async tasks
- [ ] Run initial migrations

### 1.3 Frontend Setup
- [ ] Initialize Next.js project (`npx create-next-app`)
- [ ] Configure TypeScript
- [ ] Install Tailwind CSS
- [ ] Install React Query (TanStack Query)
- [ ] Install Zustand for state management
- [ ] Set up API client (axios/fetch wrapper)

### 1.4 Docker & Infrastructure
- [ ] Write `Dockerfile` for Django
- [ ] Write `Dockerfile` for Next.js
- [ ] Write `docker-compose.yml` (Postgres, Redis, Django, Next.js)
- [ ] Verify Ollama runs natively (GPU passthrough)
- [ ] Test `docker-compose up` successfully

**Phase 1 Complete:** ___

---

## Phase 2: Backend Core

**Goal:** Django models, auth, document upload, and ingestion pipeline.
**Duration:** 4-5 days

### 2.1 Django Models
- [ ] User model (Django auth)
- [ ] Document model (owner, title, file, file_type, status, chunk_count, created_at)
- [ ] Chunk model (document, text, position, embedding_id, token_count)
- [ ] Conversation model (owner, title, created_at, is_archived)
- [ ] Message model (conversation, role, content, sources, created_at)
- [ ] Run migrations

### 2.2 Authentication
- [ ] Install djangorestframework-simplejwt
- [ ] Configure JWT settings (access: 15 min, refresh rotation)
- [ ] Create login endpoint (`POST /api/auth/login/`)
- [ ] Create refresh endpoint (`POST /api/auth/refresh/`)
- [ ] Add authentication middleware/permissions
- [ ] Test auth flow

### 2.3 Document Upload
- [ ] Create document upload endpoint (`POST /api/documents/`)
- [ ] Implement file validation (PDF, TXT, MD only)
- [ ] Add file size limit (20 MB default)
- [ ] Sanitize filenames (prevent path traversal)
- [ ] Store file to filesystem
- [ ] Create Document record with status=pending
- [ ] Return document metadata on success

### 2.4 Document Management
- [ ] List user's documents (`GET /api/documents/`)
- [ ] Filter by owner (row-level isolation)
- [ ] Delete document endpoint (`DELETE /api/documents/{id}/`)
- [ ] Cascade delete chunks on document deletion
- [ ] Return status, chunk_count, created_at

### 2.5 Ingestion Pipeline
- [ ] Set up Celery task for async ingestion
- [ ] Implement text extraction (PyMuPDF/pdfplumber)
- [ ] Port chunking logic from skeleton script
- [ ] Port embedding generation from skeleton script
- [ ] Create FAISS index management
- [ ] Store chunk records with embedding_id references
- [ ] Update document status (pending → processing → ready/error)
- [ ] Handle ingestion errors (corrupted file, empty doc)
- [ ] Log ingestion metrics (duration, chunk count)

**Phase 2 Complete:** ___

---

## Phase 3: RAG Pipeline

**Goal:** Vector retrieval, Ollama integration, and streaming query endpoint.
**Duration:** 4-5 days

### 3.1 Vector Store
- [ ] FAISS index initialization
- [ ] Add vectors to index during ingestion
- [ ] Remove vectors on document deletion
- [ ] Persist index to disk
- [ ] Load index on startup

### 3.2 Retrieval
- [ ] Embed question using sentence-transformers
- [ ] Cosine similarity search (top-k)
- [ ] Configurable TOP_K (default 4)
- [ ] Return chunks with scores and metadata
- [ ] Filter by owner (user isolation)
- [ ] Handle empty/no-results case

### 3.3 Ollama Integration
- [ ] Install Ollama client library
- [ ] Configure model name via env var
- [ ] Implement prompt assembly (system + context + question)
- [ ] Call Ollama API
- [ ] Handle streaming response
- [ ] Parse and yield tokens

### 3.4 Query Endpoint
- [ ] Create query endpoint (`POST /api/conversations/{id}/query/`)
- [ ] Validate request body (question required)
- [ ] Embed question → retrieve chunks → generate answer
- [ ] Stream response via SSE
- [ ] Send `token` events with text chunks
- [ ] Send `done` event with sources
- [ ] Handle "no relevant passage" case (don't hallucinate)

### 3.5 Conversation Management
- [ ] Create conversation endpoint (`POST /api/conversations/`)
- [ ] List user's conversations (`GET /api/conversations/`)
- [ ] Get conversation messages (`GET /api/conversations/{id}/messages/`)
- [ ] Delete conversation (`DELETE /api/conversations/{id}/`)
- [ ] Archive conversation (optional)
- [ ] Persist message history (question, answer, sources)

**Phase 3 Complete:** ___

---

## Phase 4: Frontend

**Goal:** Next.js UI with auth, document management, and streaming chat.
**Duration:** 5-6 days

### 4.1 Authentication UI
- [ ] Login page (username/password form)
- [ ] JWT token storage (localStorage/cookie)
- [ ] Auth context/provider
- [ ] Protected routes (redirect to login)
- [ ] Logout functionality
- [ ] Token refresh handling

### 4.2 Layout & Navigation
- [ ] Workspace layout (sidebar + main panel)
- [ ] Responsive design (mobile-friendly)
- [ ] Navigation between chat and documents
- [ ] Empty states for no docs / no conversations

### 4.3 Document Management UI
- [ ] Document panel in sidebar
- [ ] Upload button with drag-and-drop zone
- [ ] File type validation (client-side)
- [ ] Upload progress indicator
- [ ] Document list with status badges (pending/processing/ready/error)
- [ ] Chunk count display
- [ ] Delete document with confirmation
- [ ] Auto-refresh status during ingestion

### 4.4 Chat Interface
- [ ] Chat view with message bubbles
- [ ] User message input
- [ ] Streaming assistant response display
- [ ] Sources block (collapsible, under assistant messages)
- [ ] Source excerpt display (document name + text)
- [ ] Link to view full passage (optional)
- [ ] Loading state during generation
- [ ] Scroll to bottom on new message

### 4.5 Conversation Management UI
- [ ] Conversation list in sidebar
- [ ] Create new conversation
- [ ] Rename conversation (inline edit)
- [ ] Archive conversation
- [ ] Delete conversation with confirmation
- [ ] Switch between conversations
- [ ] Load message history on select

### 4.6 State Management & API
- [ ] React Query for API requests (caching, mutations)
- [ ] Zustand store for chat state
- [ ] API client with auth headers
- [ ] Error handling and toast notifications
- [ ] SSE client for streaming

**Phase 4 Complete:** ___

---

## Phase 5: Integration & Testing

**Goal:** End-to-end wiring, comprehensive tests, error handling.
**Duration:** 3-4 days

### 5.1 End-to-End Integration
- [ ] Frontend → Backend API connection
- [ ] Upload document → see status → ask question → get answer
- [ ] Streaming works correctly
- [ ] Sources display correctly
- [ ] Conversation history persists
- [ ] User isolation verified (User A can't see User B's data)

### 5.2 Backend Tests
- [ ] Unit tests: chunking function (empty doc, short doc, overlap)
- [ ] Unit tests: embedding generation
- [ ] Unit tests: retrieval ranking
- [ ] API tests: auth endpoints
- [ ] API tests: document upload (valid + invalid)
- [ ] API tests: document list/delete
- [ ] API tests: conversation CRUD
- [ ] API tests: query endpoint
- [ ] Permission tests (cross-user access denied)
- [ ] Error handling tests (unsupported file, empty doc)

### 5.3 Frontend Tests
- [ ] Component tests: login form
- [ ] Component tests: document upload
- [ ] Component tests: chat message rendering
- [ ] Integration tests: auth flow
- [ ] Integration tests: document management flow

### 5.4 Manual Testing
- [ ] Upload real PDF → ask known answer question → verify source
- [ ] Test with TXT file
- [ ] Test with Markdown file
- [ ] Test unsupported file type (should reject)
- [ ] Test out-of-scope question (should say "I don't know")
- [ ] Test page refresh (history persists)
- [ ] Test concurrent users (if possible)

### 5.5 Edge Cases & Error Handling
- [ ] Corrupted PDF handling
- [ ] Empty document handling
- [ ] Very large document handling
- [ ] Network errors (frontend → backend)
- [ ] Ollama downtime handling
- [ ] Rate limiting (if applicable)

**Phase 5 Complete:** ___

---

## Phase 6: Polish & Documentation

**Goal:** Final touches, documentation, demo preparation.
**Duration:** 2 days

### 6.1 Documentation
- [ ] Write README.md with setup instructions
- [ ] Document Ollama installation + model pulling
- [ ] Document environment variables
- [ ] Add architecture diagram
- [ ] Write API documentation (or use DRF browsable API)

### 6.2 Docker Finalization
- [ ] Test full `docker-compose up` flow
- [ ] Verify all services start correctly
- [ ] Test health checks
- [ ] Document Docker troubleshooting

### 6.3 Sample Data
- [ ] Create sample PDF for demo
- [ ] Create seed script or instructions
- [ ] Write 5-10 sample questions with expected answers

### 6.4 Performance & Optimization
- [ ] Profile ingestion speed
- [ ] Profile query latency
- [ ] Optimize chunk size if needed
- [ ] Add structured logging
- [ ] Log key metrics (duration, chunk count, model used)

### 6.5 Demo Preparation
- [ ] Record demo video or GIF
- [ ] Write demo script (step-by-step walkthrough)
- [ ] Create screenshots for README
- [ ] Final code review and cleanup

**Phase 6 Complete:** ___

---

## Final Checklist

- [ ] All phases complete
- [ ] `docker-compose up` runs successfully
- [ ] Can upload document and get coherent answer with sources
- [ ] Out-of-scope question returns "I don't know"
- [ ] Conversation history persists across refresh
- [ ] User isolation enforced
- [ ] README is complete and accurate
- [ ] Demo video/GIF recorded
- [ ] Code pushed to repository

---

**Last Updated:** ___
**Current Phase:** ___
**Blockers:** ___

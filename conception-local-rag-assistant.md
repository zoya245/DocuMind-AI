# Conception Document — Local RAG Assistant

**Django REST Framework + Next.js — a fully local, document question-answering system**

**Author:** Mohamed BEL-ASSAL — AI / Data Engineer
**Version:** 1.0 — August 18, 2026
**Companion to:** Technical Specification (CDC) v2.0

---

## 1. Purpose of this document

The Technical Specification (CDC) defines *what* the system must do. This conception document defines *how* it is built: the system architecture, the use cases, the data model, and the key interaction flows, expressed as UML diagrams. It is the bridge between the CDC and the implementation phases (Phase 2–4 of the project plan).

---

## 2. System Architecture

Three tiers, all running on a single developer machine (i5 13th Gen, 16 GB RAM, RTX 3050 6 GB VRAM), with Ollama running natively for GPU passthrough while everything else runs inside Docker Compose.

```mermaid
flowchart LR
    subgraph HOST["Developer machine — i5 13th Gen · 16 GB RAM · RTX 3050 6 GB VRAM"]
        User(["User"])

        subgraph DOCKER["docker-compose.yml"]
            direction LR
            Next["Next.js<br/>React + TypeScript<br/>Tailwind · React Query<br/>SSE client"]
            Django["Django + DRF<br/>REST API (JWT auth)<br/>Query orchestration<br/>SSE streaming endpoint"]
            Celery["Celery Worker<br/>Async ingestion tasks"]
            Postgres[("PostgreSQL<br/>Users, Documents,<br/>Conversations, Messages")]
            Redis[("Redis<br/>Celery broker")]
            FAISS[("FAISS Index<br/>local vector store<br/>mounted volume")]
        end

        Ollama["Ollama<br/>llama3.2:3b<br/>native, GPU passthrough<br/>(outside Docker)"]

        User <-- HTTPS / SSE --> Next
        Next <-- REST API / SSE --> Django
        Django -- ORM --> Postgres
        Django -- enqueue task --> Redis
        Redis -- pulled by --> Celery
        Celery -- write chunks / status --> Postgres
        Celery -- index vectors --> FAISS
        Django -- top-k search --> FAISS
        Django <-- prompt / token stream --> Ollama
    end
```

**Key architectural decisions**

| Decision | Rationale |
|---|---|
| Ollama runs natively, not in Docker | GPU passthrough to Docker on Windows/WSL is fragile; native install gives reliable CUDA access on the RTX 3050 |
| FAISS index as a mounted volume, not a service | No separate vector-DB process needed at this scale; simplest thing that works for a single-user demo |
| Celery + Redis for ingestion | Text extraction + embedding of a large PDF can take seconds to minutes — must not block the request/response cycle |
| SSE instead of WebSockets | One-directional token streaming only; SSE is simpler to implement and debug on both Django and Next.js |

---

## 3. Use Case Diagram

```mermaid
flowchart LR
    User((User))

    subgraph SYS["Local RAG Assistant"]
        UC1(["Login"])
        UC2(["Upload document"])
        UC3(["List / view documents"])
        UC4(["Delete document"])
        UC5(["Create conversation"])
        UC6(["Ask question"])
        UC7(["Retrieve relevant chunks"])
        UC8(["Generate answer<br/>(local LLM)"])
        UC9(["View cited sources"])
        UC10(["Rename conversation"])
        UC11(["Archive / delete conversation"])
        UC12(["Browse conversation history"])
    end

    User --> UC1
    User --> UC2
    User --> UC3
    User --> UC4
    User --> UC5
    User --> UC6
    User --> UC9
    User --> UC10
    User --> UC11
    User --> UC12

    UC6 -.include.-> UC7
    UC6 -.include.-> UC8
    UC2 -.include.-> UC1
    UC6 -.include.-> UC1
```

**Use case notes**

- **UC6 – Ask question** is the core use case. It always includes UC7 (retrieval) and UC8 (generation) — a question is never answered without going through both steps.
- **UC2 – Upload document** and **UC6 – Ask question** both require an authenticated session (include UC1).
- Out of scope for V1 (per CDC §5.2): role-based access control, multi-tenant administration.

---

## 4. Class Diagram (Django data model)

```mermaid
classDiagram
    class User {
        +id: UUID
        +username: str
        +password_hash: str
        +email: str
    }

    class Document {
        +id: UUID
        +owner: User
        +title: str
        +file: FileField
        +file_type: str
        +status: str
        +chunk_count: int
        +created_at: datetime
    }

    class Chunk {
        +id: UUID
        +document: Document
        +text: str
        +position: int
        +embedding_id: str
        +token_count: int
    }

    class Conversation {
        +id: UUID
        +owner: User
        +title: str
        +is_archived: bool
        +created_at: datetime
    }

    class Message {
        +id: UUID
        +conversation: Conversation
        +role: str
        +content: str
        +sources: JSON
        +created_at: datetime
    }

    User "1" --> "*" Document : owns
    User "1" --> "*" Conversation : owns
    Document "1" --> "*" Chunk : contains
    Conversation "1" --> "*" Message : contains
```

**Notes**

- `Document.status` is one of `pending | processing | ready | error` (CDC §7.1, F1.3).
- `Chunk.embedding_id` references the vector's position/id in the FAISS index — the chunk row itself never stores the raw vector.
- `Message.sources` stores the list of `{document, excerpt}` objects returned with an assistant answer, so history reload doesn't require re-running retrieval.

---

## 5. Sequence Diagram — Document Ingestion

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Next.js
    participant API as Django API
    participant DB as PostgreSQL
    participant Q as Redis
    participant W as Celery Worker
    participant VS as FAISS Index

    U->>FE: Select file, click Upload
    FE->>API: POST /api/documents/ (file)
    API->>API: Validate type & size, sanitize filename
    API->>DB: Create Document (status=pending)
    API->>Q: Enqueue ingestion task
    API-->>FE: 201 Created (document metadata)
    FE-->>U: Show status = pending

    Q->>W: Deliver task
    W->>DB: Update status = processing
    W->>W: Extract text (PyMuPDF)
    W->>W: Chunk text (size + overlap)
    W->>W: Compute embeddings (sentence-transformers)
    W->>VS: Add vectors to index
    W->>DB: Create Chunk rows (embedding_id refs)
    W->>DB: Update Document (status=ready, chunk_count)

    FE->>API: GET /api/documents/ (poll)
    API->>DB: Fetch document status
    API-->>FE: status = ready
    FE-->>U: Document ready to query
```

---

## 6. Sequence Diagram — RAG Query (Question Answering)

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Next.js
    participant API as Django API
    participant VS as FAISS Index
    participant LLM as Ollama
    participant DB as PostgreSQL

    U->>FE: Type question, press Send
    FE->>API: POST /api/conversations/{id}/query/ (SSE)
    API->>API: Embed question (sentence-transformers)
    API->>VS: Cosine similarity search (top-k=4)
    VS-->>API: Ranked chunks + scores

    alt no chunk above relevance threshold
        API-->>FE: event: done (no relevant passage)
        FE-->>U: "I don't have that information"
    else relevant chunks found
        API->>API: Assemble prompt (system + context + question)
        API->>LLM: Generate (stream)
        loop token stream
            LLM-->>API: token
            API-->>FE: event: token
            FE-->>U: Render token (live)
        end
        LLM-->>API: generation complete
        API-->>FE: event: done (sources)
        FE-->>U: Show sources (document + excerpt)
        API->>DB: Persist Message (question, answer, sources)
    end
```

---

## 7. Deployment view

```mermaid
flowchart TB
    subgraph Compose["docker-compose up"]
        direction TB
        FE2["next-app<br/>:3000"]
        BE2["django-api<br/>:8000"]
        WK["celery-worker"]
        PG[("postgres<br/>:5432")]
        RD[("redis<br/>:6379")]
    end
    OL["ollama<br/>:11434 (native, host)"]

    FE2 --> BE2
    BE2 --> PG
    BE2 --> RD
    WK --> RD
    WK --> PG
    BE2 -. HTTP .-> OL
```

Ollama is intentionally excluded from `docker-compose.yml` (CDC §12, Portability) so it keeps native GPU access; the Django container reaches it over `host.docker.internal` (or the host's LAN IP on Linux).

---

## 8. Traceability to the CDC

| Conception element | CDC reference |
|---|---|
| Architecture diagram (§2) | §9 Technical Architecture, §12 Non-Functional Requirements |
| Use case diagram (§3) | §7 Detailed Functional Specifications |
| Class diagram (§4) | §10 Data Model (Django) |
| Ingestion sequence (§5) | §7.1 Document management, F1.2–F1.3 |
| RAG query sequence (§6) | §7.2 Question answering, F2.2–F2.6, §11.2 API example |
| Deployment view (§7) | §14 Deliverables, §16 Risks and Constraints |

---

## 9. Next steps

1. Freeze `CHUNK_SIZE` / `OVERLAP` / `TOP_K` values from the Phase 0 walking-skeleton results before finalizing the `Chunk` model.
2. Confirm the relevance-score threshold used for the "no relevant passage" branch in §6 (currently open — needs a value from skeleton testing).
3. Use this document as the basis for the Phase 2 Django model migrations and the Phase 3 query-endpoint implementation.

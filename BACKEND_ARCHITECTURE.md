# Backend Architecture Plan — RAG Demo

## 1. Project Structure

```
rag_demo/
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── config/                          # Django project config
│   │   ├── __init__.py
│   │   ├── settings.py
│   │   ├── urls.py
│   │   ├── celery.py
│   │   ├── wsgi.py
│   │   └── asgi.py
│   └── rag/                             # Single domain app
│       ├── __init__.py
│       ├── models.py
│       ├── admin.py
│       ├── apps.py
│       ├── urls.py
│       ├── views.py
│       ├── serializers.py
│       ├── permissions.py
│       ├── tasks.py
│       └── services/
│           ├── __init__.py
│           ├── config.py
│           ├── ingestion.py
│           ├── retrieval.py
│           └── generation.py
├── docker-compose.yml
├── .env.example
└── .env
```

---

## 2. Models (`rag/models.py`)

```python
from django.conf import settings
from django.db import models


class Document(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        ERROR = "error", "Error"

    id = models.AutoField(primary_key=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    title = models.CharField(max_length=255)
    file = models.FileField(upload_to="documents/%Y/%m/")
    file_type = models.CharField(max_length=10)  # pdf, txt, md
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    chunk_count = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Chunk(models.Model):
    id = models.AutoField(primary_key=True)
    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    text = models.TextField()
    position = models.PositiveIntegerField()
    embedding_id = models.IntegerField(null=True, blank=True)
    token_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return f"Chunk {self.position} of {self.document.title}"


class Conversation(models.Model):
    id = models.AutoField(primary_key=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversations",
    )
    title = models.CharField(max_length=255, default="New Conversation")
    created_at = models.DateTimeField(auto_now_add=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Message(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    id = models.AutoField(primary_key=True)
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField()
    sources = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.role}: {self.content[:50]}"
```

---

## 3. Services Layer (`rag/services/`)

### 3.1 Config (`services/config.py`)

All tuning constants in one place:

```python
import os

# Chunking
CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", 500))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", 50))

# Embeddings
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
EMBEDDING_DIMENSION = 384  # Fixed for all-MiniLM-L6-v2

# Retrieval
TOP_K = int(os.environ.get("TOP_K", 4))
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", 0.3))

# LLM
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")

# File upload
MAX_FILE_SIZE_MB = int(os.environ.get("MAX_FILE_SIZE_MB", 20))
ALLOWED_FILE_TYPES = {"pdf", "txt", "md"}

# FAISS
FAISS_INDEX_PATH = os.environ.get("FAISS_INDEX_PATH", "faiss_index")
```

### 3.2 Ingestion (`services/ingestion.py`)

```python
# Functions:
# - extract_text(file_path, file_type) -> str
#   Uses PyMuPDF for PDF, plain read for TXT/MD
#
# - chunk_text(text, document_name) -> List[Chunk]
#   Fixed-size chunking with overlap, returns Chunk dataclasses
#
# - generate_embeddings(texts: List[str]) -> np.ndarray
#   Uses sentence-transformers all-MiniLM-L6-v2
#
# - ingest_document(document_id: int) -> None
#   Full pipeline: extract -> chunk -> embed -> store in DB + FAISS
```

### 3.3 Retrieval (`services/retrieval.py`)

```python
# Functions:
# - load_faiss_index() -> faiss.Index
#   Loads index from disk, creates new if not exists
#
# - add_to_index(embeddings: np.ndarray, chunk_ids: List[int]) -> None
#   Add vectors to FAISS index
#
# - remove_from_index(chunk_ids: List[int]) -> None
#   Remove vectors (rebuild index for V1)
#
# - search_index(query_embedding: np.ndarray, top_k: int) -> List[Tuple[int, float]]
#   Returns (chunk_id, score) pairs
#
# - retrieve_relevant_chunks(question: str, user_id: int) -> List[RetrievalResult]
#   Embed question -> search FAISS -> filter by user ownership -> return chunks
```

### 3.4 Generation (`services/generation.py`)

```python
# Functions:
# - assemble_prompt(question: str, context_chunks: List[RetrievalResult]) -> str
#   System instruction + context + question
#
# - query_ollama_streaming(prompt: str) -> Generator[str, None, None]
#   Calls Ollama API, yields tokens one by one
#
# - generate_answer(question: str, user_id: int) -> Tuple[Generator, List[RetrievalResult]]
#   Full pipeline: retrieve -> assemble prompt -> generate
```

---

## 4. Views & API Endpoints (`rag/views.py`)

### Authentication

| Method | Endpoint | View | Description |
|--------|----------|------|-------------|
| POST | `/api/auth/login/` | `LoginView` | Returns JWT access + refresh tokens |
| POST | `/api/auth/refresh/` | `TokenRefreshView` | Refreshes access token |

### Documents

| Method | Endpoint | View | Description |
|--------|----------|------|-------------|
| POST | `/api/documents/` | `DocumentUploadView` | Upload file, queue ingestion, return 202 |
| GET | `/api/documents/` | `DocumentListView` | List user's documents with status |
| DELETE | `/api/documents/{id}/` | `DocumentDeleteView` | Delete document + chunks + FAISS vectors |

### Conversations

| Method | Endpoint | View | Description |
|--------|----------|------|-------------|
| POST | `/api/conversations/` | `ConversationCreateView` | Create new conversation |
| GET | `/api/conversations/` | `ConversationListView` | List user's conversations |
| GET | `/api/conversations/{id}/messages/` | `MessageListView` | Get conversation history |
| DELETE | `/api/conversations/{id}/` | `ConversationDeleteView` | Delete conversation + messages |

### Query (Streaming)

| Method | Endpoint | View | Description |
|--------|----------|------|-------------|
| POST | `/api/conversations/{id}/query/` | `QueryView` | Submit question, SSE stream response |

### Query View Implementation

```python
class QueryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        # 1. Validate conversation belongs to user
        # 2. Extract question from request body
        # 3. Save user message to DB
        # 4. Call generate_answer() which returns a generator
        # 5. Return StreamingHttpResponse with SSE content type

        def event_generator():
            # Send token events
            for token in answer_generator:
                yield f"event: token\ndata: {json.dumps({'text': token})}\n\n"

            # Save assistant message + sources to DB
            # Send done event with sources
            yield f"event: done\ndata: {json.dumps({'sources': sources})}\n\n"

        response = StreamingHttpResponse(
            event_generator(),
            content_type="text/event-stream"
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
```

---

## 5. Celery Tasks (`rag/tasks.py`)

```python
from celery import shared_task
from django.db import transaction


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def ingest_document_task(self, document_id: int):
    """Async document ingestion pipeline."""
    from rag.services.ingestion import ingest_document

    with transaction.atomic():
        doc = Document.objects.select_for_update().get(id=document_id)
        doc.status = Document.Status.PROCESSING
        doc.save()

    try:
        ingest_document(document_id)
    except Exception as e:
        doc.status = Document.Status.ERROR
        doc.error_message = str(e)
        doc.save()
        raise
```

---

## 6. FAISS Integration

### Index Management

```python
# rag/services/retrieval.py

class FAISSIndexManager:
    """Manages FAISS index persistence and operations."""

    def __init__(self):
        self.index_path = settings.FAISS_INDEX_PATH
        self.dimension = EMBEDDING_DIMENSION
        self.index = None
        self.id_map = []  # Maps FAISS position -> chunk DB id

    def load(self):
        """Load index from disk or create new."""
        index_file = f"{self.index_path}.index"
        map_file = f"{self.index_path}_map.json"

        if os.path.exists(index_file):
            self.index = faiss.read_index(index_file)
            with open(map_file, "r") as f:
                self.id_map = json.load(f)
        else:
            self.index = faiss.IndexFlatIP(self.dimension)
            self.id_map = []

    def save(self):
        """Persist index to disk."""
        faiss.write_index(self.index, f"{self.index_path}.index")
        with open(f"{self.index_path}_map.json", "w") as f:
            json.dump(self.id_map, f)

    def add(self, embedding: np.ndarray, chunk_id: int):
        faiss.normalize_L2(embedding.reshape(1, -1))
        self.index.add(embedding.reshape(1, -1).astype(np.float32))
        self.id_map.append(chunk_id)

    def search(self, query_embedding: np.ndarray, top_k: int):
        faiss.normalize_L2(query_embedding.reshape(1, -1))
        scores, indices = self.index.search(
            query_embedding.reshape(1, -1).astype(np.float32), top_k
        )
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx >= 0 and idx < len(self.id_map):
                results.append((self.id_map[idx], float(score)))
        return results
```

### Startup Loading

```python
# rag/apps.py

class RagConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "rag"

    def ready(self):
        from rag.services.retrieval import index_manager
        index_manager.load()
```

---

## 7. Docker Setup

### `docker-compose.yml`

```yaml
version: "3.8"

services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: rag_demo
      POSTGRES_USER: rag_user
      POSTGRES_PASSWORD: rag_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U rag_user -d rag_demo"]
      interval: 5s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 5s
      retries: 5

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    command: >
      sh -c "python manage.py migrate &&
             python manage.py runserver 0.0.0.0:8000"
    volumes:
      - ./backend:/app
      - media_data:/app/media
      - faiss_data:/app/faiss_index
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy

  celery_worker:
    build:
      context: ./backend
      dockerfile: Dockerfile
    command: celery -A config worker -l info
    volumes:
      - ./backend:/app
      - media_data:/app/media
      - faiss_data:/app/faiss_index
    env_file:
      - .env
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy

  celery_beat:
    build:
      context: ./backend
      dockerfile: Dockerfile
    command: celery -A config beat -l info
    volumes:
      - ./backend:/app
    env_file:
      - .env
    depends_on:
      redis:
        condition: service_healthy

volumes:
  postgres_data:
  media_data:
  faiss_data:
```

### `backend/Dockerfile`

```dockerfile
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
```

### `.env.example`

```env
# Django
DJANGO_SECRET_KEY=your-secret-key-here
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# Database
DATABASE_URL=postgres://rag_user:rag_password@db:5432/rag_demo

# Redis
REDIS_URL=redis://redis:6379/0

# RAG Configuration
EMBEDDING_MODEL=all-MiniLM-L6-v2
CHUNK_SIZE=500
CHUNK_OVERLAP=50
TOP_K=4
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=llama3.2:3b
FAISS_INDEX_PATH=faiss_index

# File Upload
MAX_FILE_SIZE_MB=20
```

---

## 8. Settings Highlights (`config/settings.py`)

Key settings to configure:

```python
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    # Local
    "rag",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
}

# Celery
CELERY_BROKER_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"

# CORS
CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",  # Next.js dev server
]

# Media files
MEDIA_ROOT = os.path.join(BASE_DIR, "media")
MEDIA_URL = "/media/"
```

---

## 9. URL Configuration (`config/urls.py`)

```python
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("rag.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
```

### `rag/urls.py`

```python
from django.urls import path
from rag import views

urlpatterns = [
    # Auth
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.TokenRefreshView.as_view(), name="token-refresh"),

    # Documents
    path("documents/", views.DocumentListCreateView.as_view(), name="document-list"),
    path("documents/<int:pk>/", views.DocumentDeleteView.as_view(), name="document-delete"),

    # Conversations
    path("conversations/", views.ConversationListCreateView.as_view(), name="conversation-list"),
    path("conversations/<int:pk>/", views.ConversationDeleteView.as_view(), name="conversation-delete"),
    path("conversations/<int:pk>/messages/", views.MessageListView.as_view(), name="message-list"),
    path("conversations/<int:pk>/query/", views.QueryView.as_view(), name="query"),
]
```

---

## 10. Requirements (`backend/requirements.txt`)

```
# Django
Django>=5.0,<6.0
djangorestframework>=3.14
djangorestframework-simplejwt>=5.3
django-cors-headers>=4.3

# Database
psycopg2-binary>=2.9
dj-database-url>=2.1

# Celery
celery>=5.3
redis>=5.0

# RAG Pipeline
sentence-transformers>=3.3
faiss-cpu>=1.7
PyMuPDF>=1.24
numpy>=1.24

# Utilities
python-dotenv>=1.0
gunicorn>=21.2
uvicorn>=0.27
```

---

## 11. Implementation Order

1. **Django project setup** — `config/` folder, settings, wsgi/asgi
2. **Models + migrations** — Document, Chunk, Conversation, Message
3. **Services layer** — config.py, ingestion.py, retrieval.py, generation.py
4. **FAISS integration** — Index manager, persistence, startup load
5. **Celery setup** — celery.py, tasks.py, broker config
6. **Auth endpoints** — Login, refresh JWT
7. **Document endpoints** — Upload, list, delete
8. **Conversation endpoints** — CRUD
9. **Query endpoint** — SSE streaming with Ollama
10. **Docker** — Dockerfile, docker-compose.yml, .env
11. **Testing** — Unit tests for services, API tests for endpoints

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent.parent


def _fallback_clerk_publishable_key() -> str:
    """Dev convenience: derive the Clerk publishable key from the frontend's
    .env.local when the backend environment does not define one itself.

    Only the *public* NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY is read (it ships to
    every browser by design); CLERK_SECRET_KEY is never touched. Value is
    never logged.
    """
    candidate = BASE_DIR.parent / "frontend" / ".env.local"
    try:
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


os.environ.setdefault("CLERK_PUBLISHABLE_KEY", _fallback_clerk_publishable_key())

# DEBUG must be explicitly opted into for local dev; it defaults to False so
# an unconfigured deployment fails safe rather than leaking debug output.
DEBUG = os.environ.get("DEBUG", "False").lower() in ("true", "1", "yes")

# Well-known fallback used ONLY when DEBUG=True and no key is provided, so a
# fresh clone boots without secrets. Never valid in production (guarded below).
_INSECURE_DEV_SECRET_KEY = "django-insecure-dev-only-do-not-use-in-production"

DJANGO_SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not DJANGO_SECRET_KEY:
    if DEBUG:
        DJANGO_SECRET_KEY = _INSECURE_DEV_SECRET_KEY
    else:
        raise RuntimeError(
            "DJANGO_SECRET_KEY is not set and DEBUG=False. Define it in your "
            ".env file — generate one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(50))"'
        )
if not DEBUG and (
    DJANGO_SECRET_KEY == _INSECURE_DEV_SECRET_KEY
    or DJANGO_SECRET_KEY.startswith("your-secret")
):
    # Production-readiness guard: a placeholder/known key makes sessions and
    # password reset tokens forgeable. Fail loudly at startup instead.
    raise RuntimeError(
        "Refusing to start with DEBUG=False and a placeholder/insecure "
        "DJANGO_SECRET_KEY. Generate a real one: "
        'python -c "import secrets; print(secrets.token_urlsafe(50))"'
    )

ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
if not DEBUG and "*" in ALLOWED_HOSTS:
    raise RuntimeError(
        "ALLOWED_HOSTS must not contain '*' while DEBUG=False — it disables "
        "the Host-header check (request forgery / cache-poisoning vector). "
        "List explicit hostnames instead."
    )

# Production hardening — only meaningful (and only enabled) outside DEBUG,
# since SSL redirect breaks plain-HTTP localhost development.
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

SECRET_KEY = DJANGO_SECRET_KEY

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
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    # Local
    "rag",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database — credentials come from the environment only; no insecure
# literals in code or compose files.
POSTGRES_USER = os.environ.get("POSTGRES_USER")
POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD")
if not POSTGRES_USER or not POSTGRES_PASSWORD:
    raise RuntimeError(
        "POSTGRES_USER and POSTGRES_PASSWORD must be set in the environment "
        "(.env). No defaults are provided on purpose."
    )

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "rag_demo"),
        "USER": POSTGRES_USER,
        "PASSWORD": POSTGRES_PASSWORD,
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Django REST Framework
REST_FRAMEWORK = {
    # Clerk session JWTs are the primary credential; SimpleJWT stays as a
    # fallback for admin tooling / legacy scripts.
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rag.authentication.ClerkAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Rate limiting — rates are attached per-view via ScopedRateThrottle
    # (login / query / upload scopes). Uses the default LocMemCache, which is
    # per-process; switch to a shared cache in multi-process deployments.
    "DEFAULT_THROTTLE_RATES": {
        "login": os.environ.get("THROTTLE_LOGIN_RATE", "10/min"),
        "query": os.environ.get("THROTTLE_QUERY_RATE", "30/min"),
        "upload": os.environ.get("THROTTLE_UPLOAD_RATE", "60/hour"),
    },
}

# JWT
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    # True: every token that has been rotated is added to the blacklist
    # immediately, preventing replay attacks on old refresh tokens.
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# CORS
CORS_ALLOWED_ORIGINS = os.environ.get(
    "CORS_ALLOWED_ORIGINS", "http://localhost:3000"
).split(",")

# Clerk
CLERK_ISSUER = os.environ.get("CLERK_ISSUER", "")
CLERK_PUBLISHABLE_KEY = os.environ.get("CLERK_PUBLISHABLE_KEY", "")
CLERK_ALLOWED_ORIGINS = CORS_ALLOWED_ORIGINS

# Celery
CELERY_BROKER_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
CELERY_WORKER_POOL = "threads"

# RAG Configuration
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-large")
_MODEL_DEFAULT_DIMS = {
    "intfloat/multilingual-e5-small": 384,
    "intfloat/multilingual-e5-base": 768,
    "intfloat/multilingual-e5-large": 1024,
}
EMBEDDING_DIMENSION = int(
    os.environ.get(
        "EMBEDDING_DIMENSION",
        _MODEL_DEFAULT_DIMS.get(EMBEDDING_MODEL, 1024),
    )
)
CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", 500))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", 50))
USE_LLM_CHUNKING = os.environ.get("USE_LLM_CHUNKING", "False").lower() in ("true", "1", "yes")
EMBEDDING_BATCH_SIZE = int(os.environ.get("EMBEDDING_BATCH_SIZE", 32))
BULK_CREATE_BATCH_SIZE = int(os.environ.get("BULK_CREATE_BATCH_SIZE", 500))
TOP_K = int(os.environ.get("TOP_K", 4))
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", 0.3))
# Minimum cosine similarity for the top retrieved chunk to count as relevant;
# queries whose top chunk scores below this fall back to general knowledge.
RAG_SIMILARITY_THRESHOLD = float(os.environ.get("RAG_SIMILARITY_THRESHOLD", 0.55))
# LLM (Groq cloud API)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_TOKENS = int(os.environ.get("GROQ_MAX_TOKENS", 2048))
GROQ_GENERATION_TIMEOUT = int(os.environ.get("GROQ_GENERATION_TIMEOUT", 300))
MAX_FILE_SIZE_MB = int(os.environ.get("MAX_FILE_SIZE_MB", 20))
ALLOWED_FILE_TYPES = {"pdf", "txt", "md"}

# Hybrid retrieval
RETRIEVAL_MODE = os.environ.get("RETRIEVAL_MODE", "hybrid")
VECTOR_TOP_K = int(os.environ.get("VECTOR_TOP_K", 12))
BM25_TOP_K = int(os.environ.get("BM25_TOP_K", 12))
RRF_K = int(os.environ.get("RRF_K", 60))
# Per-stage score thresholds (see rag/services/config.py)
RRF_THRESHOLD = float(os.environ.get("RRF_THRESHOLD", 0.013))
RERANK_THRESHOLD = float(os.environ.get("RERANK_THRESHOLD", -2.0))

# Reranking
ENABLE_RERANKING = os.environ.get("ENABLE_RERANKING", "True").lower() in ("true", "1", "yes")
RERANK_MODEL = os.environ.get("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
RERANK_TOP_K = int(os.environ.get("RERANK_TOP_K", 8))

# Query expansion
ENABLE_QUERY_EXPANSION = os.environ.get("ENABLE_QUERY_EXPANSION", "False").lower() in ("true", "1", "yes")
QUERY_EXPANSION_COUNT = int(os.environ.get("QUERY_EXPANSION_COUNT", 3))

# Conversational query rewriting (follow-up questions resolve prior turns)
ENABLE_QUERY_CONTEXTUALIZATION = os.environ.get("ENABLE_QUERY_CONTEXTUALIZATION", "True").lower() in ("true", "1", "yes")
CONTEXTUALIZATION_HISTORY_TURNS = int(os.environ.get("CONTEXTUALIZATION_HISTORY_TURNS", 3))

FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries=10 torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir --default-timeout=300 --retries=10 -r requirements.txt

COPY . .

# Step 5: Add a non-root user for container security hygiene.
# We chown /app so the app can write logs and temporary files, and the
# media/ path so uploaded files land with correct ownership.
RUN useradd -m appuser && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

# The actual startup command (migrate + uvicorn) is defined in docker-compose.yml
# so it can be overridden per-service (e.g. celery_worker uses a different CMD).

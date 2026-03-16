# ── Stage 1: dependency builder ───────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# Install only what pip needs to compile wheels (no build cache kept in image)
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip --no-cache-dir \
 && pip install --prefix=/install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

# Non-root user for security
RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
COPY agent/      ./agent/
COPY tools/      ./tools/
COPY config.py   ./config.py
COPY main.py     ./main.py

# Ownership so the non-root user can read all files
RUN chown -R appuser:appuser /app

USER appuser

# All secrets are injected at runtime via environment variables.
# Copy a .env file in with --env-file, or pass individual -e flags:
#
#   docker run --env-file .env sleekflow-agent
#   docker run \
#     -e OPENAI_API_KEY=sk-... \
#     -e EMAIL_SENDER=you@gmail.com \
#     -e EMAIL_PASSWORD="xxxx xxxx xxxx xxxx" \
#     -e EMAIL_RECIPIENT=recipient@example.com \
#     sleekflow-agent
#
# Optional tuning (defaults shown):
#   -e ANALYSIS_DAYS=5
#   -e REPORT_MAX_ROWS=10
#   -e LLM_MODEL=gpt-4o
#   -e LLM_TEMPERATURE=0

CMD ["python", "main.py"]

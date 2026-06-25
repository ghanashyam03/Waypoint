# ==============================================================================
# Multi-stage Dockerfile for Personal OS
# ==============================================================================

# --- Stage 1: Build Dependencies ---
FROM python:3.12-slim AS builder

WORKDIR /app

# Disable poetry interactive prompts and prevent creation of virtual envs inside container
ENV PIP_NO_CACHE_DIR=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false

# Install compile dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install poetry
RUN pip install poetry

# Copy pyproject.toml and project description files
COPY pyproject.toml README.md ./

# Install main project dependencies (excluding development tools)
RUN poetry install --no-root --only main

# --- Stage 2: Final Run Image ---
FROM python:3.12-slim AS runner

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENV=production

# Install runtime dependencies (like libpq for postgres asyncpg) and health check tool
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed libraries and executables from builder stage
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY src/ ./src
COPY pyproject.toml ./

# Install the application locally in edit/link mode
RUN pip install -e .

EXPOSE 8000

# Run FastAPI app using Uvicorn
CMD ["uvicorn", "personal_os.main:app", "--host", "0.0.0.0", "--port", "8000"]

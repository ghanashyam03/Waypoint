#!/bin/bash
# ==============================================================================
# Bootstrap local development environment for Personal OS
# ==============================================================================

set -euo pipefail

# Ensure we are in the root directory of the project
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo ">>> Bootstrapping Personal OS Development Environment..."

# 1. Copy .env file if it doesn't exist
if [ ! -f .env ]; then
  echo ">>> .env not found. Copying .env.example to .env..."
  cp .env.example .env
else
  echo ">>> .env file already exists. Skipping copy."
fi

# 2. Build and start postgres & redis
echo ">>> Starting PostgreSQL and Redis containers..."
docker compose up -d db redis

# 3. Wait for PostgreSQL to be healthy
echo ">>> Waiting for PostgreSQL to become healthy..."
until docker compose exec -T db pg_isready -U postgres >/dev/null 2>&1; do
  echo "    PostgreSQL is not ready yet. Retrying in 2 seconds..."
  sleep 2
done
echo ">>> PostgreSQL is healthy!"

# 4. Wait for Redis to be healthy
echo ">>> Waiting for Redis to become healthy..."
until [ "$(docker compose exec -T redis redis-cli ping | tr -d '\r')" = "PONG" ]; do
  echo "    Redis is not ready yet. Retrying in 2 seconds..."
  sleep 2
done
echo ">>> Redis is healthy!"

# 5. Run Alembic migrations
echo ">>> Running database migrations..."
if command -v poetry &> /dev/null; then
  poetry run alembic upgrade head
else
  echo ">>> WARNING: Poetry is not installed in the path. Cannot run local migrations."
  echo "    Please run: alembic upgrade head"
fi

echo ">>> Bootstrap complete! You are ready to start development."

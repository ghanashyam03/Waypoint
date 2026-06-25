#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing prerequisite: $1. Install it and rerun this script." >&2
    exit 1
  fi
}

need docker
POETRY_BIN="poetry"
if ! command -v "${POETRY_BIN}" >/dev/null 2>&1; then
  if [ -x ".venv/Scripts/poetry.exe" ]; then
    POETRY_BIN=".venv/Scripts/poetry.exe"
  elif [ -x ".venv/bin/poetry" ]; then
    POETRY_BIN=".venv/bin/poetry"
  else
    echo "Missing prerequisite: poetry. Install Poetry and rerun this script." >&2
    exit 1
  fi
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker is installed but not running. Start Docker Desktop or the Docker daemon, then rerun this script." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required. Update Docker Desktop or install the Docker Compose plugin." >&2
  exit 1
fi

echo "Installing Python dependencies..."
"${POETRY_BIN}" install

"${POETRY_BIN}" run python scripts/setup_local.py "$@"

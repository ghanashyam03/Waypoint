# CHANGES.md — Personal OS

## Prompt 4 — Web API & Dashboard (current)

## Local MVP Setup Completion

### Added

- `scripts/setup_local.ps1` and `scripts/setup_local.sh` as one-command local setup entry points.
- `scripts/setup_local.py` for `.env` generation, Google credential discovery, Docker Compose provisioning, migrations, app startup, and final verification.
- `scripts/validate_env.py` to fail fast on missing placeholders and embedding dimension mismatches.
- `scripts/verify_llm_connection.py` to smoke-test OpenRouter chat and local embeddings.
- `GETTING_STARTED.md` with the linear clone-to-dashboard flow.
- `ROADMAP.md` as the canonical home for prompt-era future work.
- OpenRouter free-model fallback handling on 429/model-unavailable responses.

### Changed

- Local defaults now use OpenRouter free chat models and local `sentence-transformers` embeddings.
- `VECTOR_DIMENSION` defaults to `384` for `all-MiniLM-L6-v2`.
- Docker Compose mounts `./secrets` into the app container so Google credentials and tokens are available at runtime.

### Fixed

- Added the missing `sentence-transformers` dependency required by `LocalEmbeddingProvider`.

---

### Added

**FastAPI REST API** (`src/personal_os/api/`)
- `auth.py` — `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/status`, `GET /api/auth/me`
- `recommendations.py` — All 7 reasoning entry points exposed as REST endpoints:
  - `GET /api/recommendations/focus-today`
  - `GET /api/recommendations/focus-week`
  - `GET /api/recommendations/neglecting`
  - `GET /api/recommendations/at-risk`
  - `GET /api/recommendations/next-action`
  - `GET /api/recommendations/blockers`
  - `GET /api/recommendations/forgotten-commitments`
- `tasks.py` — CRUD: `GET /api/tasks`, `POST /api/tasks`, `GET /api/tasks/{id}`, `PATCH /api/tasks/{id}`, `DELETE /api/tasks/{id}` (soft-delete via `status=archived`)
- `goals.py` — CRUD: same pattern, soft-delete via `status=archived`
- `commitments.py` — CRUD: same pattern, soft-delete via `status=cancelled`
- `calendar.py` — `GET /api/calendar/status`, `GET /api/calendar/authorize`, `GET /api/calendar/callback`, `DELETE /api/calendar/disconnect`
- `deps.py` — Dependency providers: auth guard, DB, Redis, LLM, GCal
- `schemas.py` — Pydantic request/response schemas for tasks, goals, commitments

**Web Dashboard** (`src/personal_os/static/`)
- `index.html` — Single-page app: login screen + full dashboard layout
- `style.css` — Premium dark-mode glassmorphism design system (600+ lines)
- `app.js` — Auth flow, 5-min auto-refresh, "Why?" reasoning drawer, toast notifications

**Configuration** (`src/personal_os/config/settings.py`)
- `APP_PASSWORD_HASH` — bcrypt hash of the single-user password
- `SECRET_KEY` — signing key for session cookies
- `USER_ID` — single-user identifier (default: `"default"`)
- `GOOGLE_OAUTH_REDIRECT_URI` — OAuth callback URI for web flow

### Changed

**`src/personal_os/main.py`**
- Added all new routers (`auth`, `recommendations`, `tasks`, `goals`, `commitments`, `calendar`)
- Added `SessionMiddleware`
- Added `StaticFiles` mount for the dashboard at `/`
- Typed exception handlers now map domain errors to correct HTTP status codes:
  - `IntegrationError` / `LLMProviderError` → 502 Bad Gateway
  - `StorageError` → 503 Service Unavailable
  - `ConfigurationError` → 500 Internal Server Error
  - `PersonalOSError` (base) → 400 Bad Request

**`src/personal_os/integrations/google_calendar/`**
- Google Calendar OAuth now uses `google_auth_oauthlib.flow.Flow` (web redirect pattern)
  instead of `InstalledAppFlow.run_local_server()` (incompatible with web servers)

### Tests

- `tests/integration/test_api.py` — 18 integration tests covering:
  - Auth login/logout/status (correct/incorrect password)
  - All 7 recommendation endpoints (schema validation, reasoning_factors presence)
  - Protected endpoint 401 rejection
  - Calendar status and disconnect
  - Health endpoint reachability

---

## Prompt 3 — Multi-Agent Reasoning Pipeline

- 5 specialist agents: Context, Prioritization, Risk, Schedule, Reflection
- Coordinator with degraded-mode partial failure fallback
- Hybrid Decision Engine (deterministic scoring + LLM qualitative refinement)
- 7 query router entry points
- 84.5% test coverage

## Prompt 2 — Memory & Context Layer

- Embedding generation and long-term memory store (pgvector)
- `ContextSnapshot` builder with Redis caching
- Retrieval scoring

## Prompt 1 — Infrastructure

- FastAPI scaffolding, structured logging, DB models, LLM provider abstraction
- Redis short-term store, health check, configuration management

---

## MVP Limitations (documented)

> **Single-user only.** This system is designed for one user. There is no multi-tenant
> auth, no user registration, no JWT. Authentication is a single bcrypt-hashed password
> configured via `APP_PASSWORD_HASH` environment variable.
>
> **Google Calendar is read-only.** The integration can only read events; it cannot create,
> modify, or delete calendar entries.
>
> **LLM is optional at runtime.** If the LLM provider is not configured or fails, the system
> falls back to deterministic scoring only and sets `degraded=True` in recommendations.

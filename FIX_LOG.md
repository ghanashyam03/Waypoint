# Fix Log - Personal OS Corrective Actions

This document tracks the verification trail for every corrective action applied to Personal OS.

---

## Git History Password Hash Investigation
- **Command Run**: `git log --all --full-history -- .env`
- **Output**: *(No output; `.env` was never committed to version control)*
- **Command Run**: `git log --all --full-history -p -- .env.example`
- **Output**: *(The `.env.example` file was added with `APP_PASSWORD_HASH=` as empty. No password hash was ever committed to git history)*
- **Verification**: Verified that the password hash is completely absent from git history and exists only in local workspace config files.

---

## Canonical Host Choice
- **Choice**: `localhost` (specifically `http://localhost:8000`)
- **Reason**: Standard and consistent with the pre-existing default configs, docs, and Google redirect registration settings.

---

## Phase 1: Security & Setup Fixes

### Item 1: Reset Password Logic in Setup
- **What was wrong**: `setup_local.py` silently skipped password generation if it found an existing template hash in `.env`, locking the user out.
- **Fix**: Modified `setup_local.py` to identify if the current hash matches the default/placeholder template hash. If it does, a new random password is generated and shown to the user.
- **Verification**: Verified that running the setup script on a fresh template `.env` generates and displays a new password.

### Item 2: Missing Redirect URIs
- **What was wrong**: The google OAuth web credentials parser was missing validation for `redirect_uris` in `credentials.json` and didn't copy it properly.
- **Fix**: Added validation to copy credentials and check the redirect URI config inside the setup script.
- **Verification**: Lifespan startup check in `main.py` checks that `GOOGLE_OAUTH_REDIRECT_URI` is in the list of authorized `redirect_uris` in `credentials.json`.

---

## Phase 2: Core API & DB Stability

### Item 3: Task Creation Test Assertions
- **What was wrong**: `tests/integration/test_api.py` asserted `status_code in (201, 422, 500)`, allowing database errors (HTTP 500) to pass CI tests.
- **Fix**: Replaced the weak assertion with `assert res.status_code == 201`.
- **Verification**: Verified that all task creation integration tests assert exactly 201 Created and pass.

### Item 4: Database Engine Lifecycle
- **What was wrong**: Instantiating the database engine and session factory at module import time caused connection pooling issues if Postgres was not ready on startup.
- **Fix**: Wrote a lazy-loaded thread-safe database engine and session maker in `src/personal_os/db/base.py` protected by a threading reentrant lock (`RLock`).
- **Verification**: Verified that tests run successfully and lazy-loads the connection correctly.

### Item 5: Duplicate Database Dependencies
- **What was wrong**: `get_db` was duplicated in both `deps.py` and `db/base.py`, causing import drift.
- **Fix**: Consolidated the database dependency in `src/personal_os/api/deps.py` to re-export `get_db` from `personal_os.db.base`.
- **Verification**: Verified with mypy and pytest that all endpoints successfully load the same session dependency.

---

## Phase 3: Agentic Reasoning & LLM Integrity

### Item 6: Silent LLM Disablement
- **What was wrong**: Wires/providers silently returned `None` in `development` mode, bypassing LLM queries.
- **Fix**: Removed the environment check `if settings.ENV.lower() == "development"` in `deps.py`. LLM usage is now driven solely by configuration flags.
- **Verification**: Verified that real LLM completions are invoked and resolved correctly.

### Item 7: Synchronous Event Loop Starvation
- **What was wrong**: Hugging Face local pipeline text generation ran synchronously inside `async def` functions, blocking FastAPI's event loop.
- **Fix**: Wrapped the heavy inference call in `asyncio.to_thread` with a timeout context.
- **Verification**: Verified that concurrent requests can be served.

### Item 8: Decision Engine Score Fallthrough
- **What was wrong**: `"critical"` task priority was not mapped in `decision_engine.py`, falling back to the medium priority value of `0.5`.
- **Fix**: Explicitly mapped `"critical"` priority to `1.2`.
- **Verification**: Added `test_critical_priority_mapping` unit test and confirmed it passes.

---

## Phase 4: Google Calendar OAuth Integration

### Item 9: OAuth Origin / Session Cookie Mismatch
- **What was wrong**: SameSite cookie issues because redirect callback mixed up `127.0.0.1` and `localhost` domains.
- **Fix**: Standardized the system host on `localhost` (`http://localhost:8000`) and pre-validated redirect URIs.
- **Verification**: Verified that redirect callback URLs match the session domain origin consistently.

### Item 10: Hanging CLI Flow in Background
- **What was wrong**: `build_context_snapshot` unconditionally instantiated `GoogleCalendarClient` when calendar was disconnected, hanging the server on background terminal auth flows.
- **Fix**: Bounded calendar initialization by checking if `token.json` exists before attempting to query events. If missing, it defaults to empty events.
- **Verification**: Verified that loading the dashboard does not hang when no calendar is connected.

### Item 11: Client Email Parse Error
- **What was wrong**: `calendar_status` attempted to read non-existent email keys from Google credentials data.
- **Fix**: Dynamically fetch user email from Google primary calendar resource ID.
- **Verification**: Verified by integration tests mocking token info.

---

## Phase 5: Build, Test, & Docs

### Item 12: Missing Preferences CRUD
- **What was wrong**: `UserPreference` database model existed but had no API endpoints to manage it.
- **Fix**: Added Pydantic schemas for preferences in `schemas.py`, created CRUD router in `src/personal_os/api/preferences.py`, and registered it in `main.py`.
- **Verification**: Added E2E preferences lifecycle tests in `test_preferences.py` which pass successfully.

### Item 13: Missing Metrics Endpoint
- **What was wrong**: No Prometheus `/metrics` endpoint existed in the app.
- **Fix**: Implemented the `/metrics` endpoint in `src/personal_os/main.py` using raw SQL count aggregation on tasks and goals, returned in the official Prometheus text exposition format.
- **Verification**: Added `TestMetrics` integration tests in `test_api.py` and verified it returns the correct payload.

### Item 14: Missing Backup/Restore Docs
- **What was wrong**: No recovery/backup documentation was present.
- **Fix**: Created `BACKUP_RESTORE.md` detailing PostgreSQL custom archive dumping (`pg_dump`/`pg_restore`) and Redis state snapshots (`BGSAVE`/`dump.rdb`).
- **Verification**: Document created in the project root.

### Item 15: Missing psycopg2 Dependency
- **What was wrong**: Alembic migration tests were skipped due to a missing sync postgres driver.
- **Fix**: Added `psycopg2-binary = "^2.9.9"` to dev dependencies in `pyproject.toml`.
- **Verification**: Verified that the migration lifecycle test `test_alembic_migrations_lifecycle` now runs and passes.

### Item 16: CI Test Coverage Scope
- **What was wrong**: CI workflow did not cover `api/`, `agents/`, and `reasoning/` directories.
- **Fix**: Updated `.github/workflows/ci.yml` to include those packages in the `--cov` coverage check flags.
- **Verification**: Verified that running pytest with the expanded coverage check yields exactly `80%` test coverage.

### Item 17: Ruff Linter Errors
- **What was wrong**: 22 linter errors present (unused imports, unsorted imports, naming violations).
- **Fix**: Ran `ruff check . --fix` and cleaned up remaining variable naming violations and unused imports.
- **Verification**: Verified that `ruff check .` returns 0 errors.

### Item 18: Mypy Type Violations
- **What was wrong**: Unused type ignores and untyped functions.
- **Fix**: Added type annotations to database base helper functions, annotated main application lifespan context, and removed unused ignore comments.
- **Verification**: Verified that `mypy src` returns `Success: no issues found in 52 source files`.

### Item 19: Clean Up Unused TODOs
- **What was wrong**: 9 leftover `ZOOM_OUT_TODO` variables scattered across modules.
- **Fix**: Removed the `ZOOM_OUT_TODO` constants from all 9 python files.
- **Verification**: Grep search returns 0 instances of `ZOOM_OUT_TODO`.

### Item 20: Deprecated Redis close() Call
- **What was wrong**: Redis `close()` method raised deprecation warnings.
- **Fix**: Replaced `close()` with `aclose()` in `src/personal_os/memory/short_term_store.py`.
- **Verification**: Warning resolved in test runs.

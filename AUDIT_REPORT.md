# Personal OS - Rigorous, Adversarial Audit Report

This report presents a comprehensive, adversarial audit of the **Personal OS** codebase against its original 6-prompt specification and the symptom reports provided by the user.

---

## Executive Summary

Personal OS is designed to be an agentic chief-of-staff system driven by a multi-agent reasoning pipeline. In its current implementation, the system is **broken in practice**. The audit has identified critical bugs, architectural defects, and security/specification gaps that cause the main symptoms reported by the user:

1. **LLM Calls Do Not Respond / Hang Indefinitely (Severity: CRITICAL)**: The running web application never makes LLM calls because the dependency injection provider (`src/personal_os/api/deps.py`) silently returns `None` if the environment is set to `development` (which is the default). Furthermore, the local LLM provider runs heavy Hugging Face text generation synchronously, blocking the async event loop and starving all concurrent API requests.
2. **Google Calendar Auth Fails Repeatedly (Severity: CRITICAL)**: A redirect origin mismatch between `http://127.0.0.1:8000` (where the user logs in) and `http://localhost:8000` (the configured Google redirect URI) causes the browser to drop the session cookie containing the PKCE `google_oauth_code_verifier`. This raises an immediate HTTP 400 error. Additionally, if the calendar is disconnected, any dashboard load triggers a blocking command-line server flow on the backend, hanging the FastAPI process.
3. **Preset / Confusing Password (Severity: HIGH)**: The local setup script (`setup_local.py`) skips password generation if it finds an existing `APP_PASSWORD_HASH` key in `.env`. Since `.env` is initialized with a pre-configured hash from the workspace template, the script silently keeps the template hash and prints nothing to the console, leaving the user locked out.
4. **Task Creation Fails / Weak Verification (Severity: HIGH)**: Database engine and session factory initialization are performed at module import time. Any database connection drop or initialization delay results in a persistent broken engine state. The integration test suite masks this behavior by asserting that HTTP 500 is a "valid" response code during task creation tests.

---

## Layer-by-Layer Conformance Audit

The requirements from all 6 prior implementation prompts were audited against the actual source code.

| Layer | Requirement Description | Status | Verification & Evidence |
| :--- | :--- | :---: | :--- |
| **1. Infrastructure** | Config via Pydantic Settings from `.env`, no hardcoded secrets | **✅ CONFORMS** | Defined in [settings.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/config/settings.py). No secrets found in source. |
| | structlog JSON logging with correlation IDs | **✅ CONFORMS** | Configured in [logging.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/core/logging.py) and injected in [main.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/main.py#L60-L75). |
| | Postgres + pgvector schema | **✅ CONFORMS** | Database models defined in `src/personal_os/db/models/`. pgvector vector type used in [memory_record.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/db/models/memory_record.py#L31-L32). |
| | Redis-backed short-term store | **✅ CONFORMS** | Implemented in [short_term_store.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/short_term_store.py). |
| | LLMProvider abstraction | **⚠ PARTIALLY CONFORMS** | Adapters exist, but the local model adapter runs synchronously in the event loop ([local_provider.py:L89](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/llm/local_provider.py#L89)), blocking requests. LLM injection is also disabled in dev environment ([deps.py:L116-L117](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/deps.py#L116-L117)). |
| | Google Calendar OAuth2 client | **🔥 PRESENT BUT BROKEN** | Web flow has session/origin mismatches ([calendar.py:L94-L95](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/calendar.py#L94-L95)), and background routines trigger a blocking desktop CLI server ([auth.py:L74-L76](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/integrations/google_calendar/auth.py#L74-L76)). |
| | Docker Compose config | **✅ CONFORMS** | Configured in [docker-compose.yml](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/docker-compose.yml). |
| | CI checks for lint/type/tests | **⚠ PARTIALLY CONFORMS** | Workflow exists, but CI test coverage excludes the `api/`, `agents/`, and `reasoning/` packages. Ruff and Mypy currently fail on local codebase checks. |
| **2. Memory & Context** | Embedding generation, provider-agnostic | **✅ CONFORMS** | Classes defined in [factory.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/llm/factory.py#L47-L75). |
| | Long-term memory write with deduplication | **✅ CONFORMS** | Cosine similarity threshold logic implemented in [long_term_store.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/long_term_store.py#L101-L129). |
| | Long-term memory retrieval with pgvector + recency blending | **✅ CONFORMS** | Blended ranking formula implemented in [long_term_store.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/long_term_store.py#L177-L197). |
| | ContextSnapshot model and conflict/free-block detection | **⚠ PARTIALLY CONFORMS** | Interval arithmetic in [synthesis.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/integrations/google_calendar/synthesis.py) is correct. However, `build_context_snapshot` instantiates a client that triggers CLI authentication when calendar is disconnected ([context_builder.py:L109](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/context_builder.py#L109)). |
| | Redis caching of snapshots | **✅ CONFORMS** | Handled in [context_builder.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/context_builder.py#L113-L123). |
| **3. Agentic Reasoning** | Multi-agent pipeline | **✅ CONFORMS** | Specialists and Coordinator implemented in `src/personal_os/agents/`. |
| | Weighted Decision Engine formula | **⚠ PARTIALLY CONFORMS** | Formula exists in [decision_engine.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/reasoning/decision_engine.py). However, the `"critical"` priority value is not mapped and falls back to `0.5` (same as medium). |
| | Versioned prompt template files | **✅ CONFORMS** | Prompt text files located in [prompts/](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/reasoning/prompts/). |
| | Seven distinct query entry points | **✅ CONFORMS** | Entry points defined in [query_router.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/reasoning/query_router.py). |
| | Traceability via ReasoningFactors | **✅ CONFORMS** | Populated in [decision_engine.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/reasoning/decision_engine.py#L250-L281). |
| | Coordinator graceful degradation | **✅ CONFORMS** | Agent failures wrapped in try-catch in [coordinator.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/agents/coordinator.py#L48-L111). |
| **4. API & Dashboard** | FastAPI REST API exposing all endpoints | **✅ CONFORMS** | Exposed in [recommendations.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/recommendations.py) and other routers. |
| | CRUD for tasks, goals, commitments | **✅ CONFORMS** | Routers implemented in `src/personal_os/api/`. |
| | CRUD for user preferences | **❌ MISSING** | `UserPreference` database model exists, but no REST endpoints are defined to manage preferences. |
| | Focus Today dashboard with "Why?" expansion | **✅ CONFORMS** | Rendered in [index.html](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/static/index.html) and [app.js](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/static/app.js). |
| | Single-user bcrypt auth with session cookies | **✅ CONFORMS** | Implemented in [deps.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/deps.py#L51-L76). |
| | First-run Google Calendar connect flow | **🔥 PRESENT BUT BROKEN** | Web authorization endpoints exist, but fail due to cookie/domain mismatches and missing client configuration. |
| **5. Observability** | Request tracing/correlation IDs | **✅ CONFORMS** | Implemented in [main.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/main.py#L60-L75). |
| | `/metrics` endpoint | **❌ MISSING** | No Prometheus `/metrics` endpoint exists in the application. |
| | E2E tests against Postgres/Redis | **✅ CONFORMS** | Integration test suite runs in docker environment. |
| | Production Dockerfile | **✅ CONFORMS** | Dockerfile multi-stage build exists in root directory. |
| | Backup/restore and deployment docs | **❌ MISSING** | Documentation on deployment is sparse, and backup/restore documentation is entirely absent. |
| | No stray TODOs | **⚠ PARTIALLY CONFORMS** | 9 unresolved `ZOOM_OUT_TODO` variables remain in the code. |
| **6. Local Setup** | Idempotent setup script | **⚠ PARTIALLY CONFORMS** | Setup script exists but hides the login password if `.env` has a template hash. |
| | Working fallback model configuration | **✅ CONFORMS** | Fallback model lists configured in [openrouter_provider.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/llm/openrouter_provider.py#L14-L19). |
| | Startup self-test verification | **🔥 PRESENT BUT BROKEN** | Self-test passes by bypassing runtime dependencies, creating a false sense of success while the actual app is broken. |

---

## Detailed Root-Cause Analysis for User Symptoms

### S1: Task Creation Fails or Behaves Incorrectly

*   **Exact Failure Point**: Database engine instantiation in [base.py:L11-L22](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/db/base.py#L11-L22) and duplicate database session dependencies.
*   **Observed Behavior**: Attempting to add a task fails. The frontend displays a non-actionable error toast, e.g. `Could not add task: HTTP 500`.
*   **Why it Happens**:
    1.  **Module-level Initialization**: The database `engine` and `AsyncSessionLocal` session maker are created at module import time in `base.py`. If the Postgres database container is not ready, healthy, or momentarily drops connectivity when the code is imported, the connection pooling mechanism enters a broken state and does not recover.
    2.  **Drifting Dependencies**: `get_db` is implemented twice: in [base.py:L31-L38](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/db/base.py#L31-L38) and [deps.py:L84-L91](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/deps.py#L84-L91). API endpoints use the dependency in `deps.py`, whereas system verification and health routes use `db.base.get_db`, causing drift.
    3.  **Weak Test Assertions**: In [test_api.py:L467](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/tests/integration/test_api.py#L467), the integration test `test_create_task` asserts `assert res.status_code in (201, 422, 500)`. This allows test runs in CI to pass even if the task endpoint raises a 500 Internal Server Error, masking real database write failures.

---

### S2: Login/Auth Preset Password

*   **Exact Failure Point**: Configuration checks in [setup_local.py:L256-L262](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/scripts/setup_local.py#L256-L262).
*   **Observed Behavior**: The dashboard prompts the user for a password, but the user does not know what password to input, as the setup script never displayed one.
*   **Why it Happens**:
    1.  The setup script reads the existing `.env` file first: `current = read_env()`.
    2.  The template `.env` in the repository has a pre-populated hash: `APP_PASSWORD_HASH=$2b$12$pNzsxJxKXc2ZaCXHo9EnPOVkYzNOtsqUo/FzT1kVilr78PRuiCWP6`.
    3.  The setup script checks:
        ```python
        if args.password or args.reset_password or not current.get("APP_PASSWORD_HASH"):
        ```
        Because `current.get("APP_PASSWORD_HASH")` evaluates to a truthy string (the template hash), the script skips generating a new password and falls back to `password_hash = current["APP_PASSWORD_HASH"]`.
    4.  It prints `"unchanged from existing .env"` and never outputs a plaintext password. The user is locked out unless they run the script with `--reset-password`.

---

### S3: Google Calendar Auth Failures

*   **Exact Failure Points**:
    1.  Missing property in [credentials.json:L1](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/secrets/credentials.json#L1).
    2.  SameSite Cookie / Redirect Origin mismatch in [main.py:L78-L84](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/main.py#L78-L84) and [calendar.py:L87-L95](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/calendar.py#L87-L95).
    3.  Unconditional instantiation of `GoogleCalendarClient` in [context_builder.py:L109](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/memory/context_builder.py#L109).
*   **Observed Behavior**: The Google OAuth flow fails with `Missing OAuth code verifier` or hangs the FastAPI server indefinitely. If connected, the email displays as `None` in the dashboard.
*   **Why it Happens**:
    1.  **Missing redirect_uris**: The client secrets file `secrets/credentials.json` does not contain the `redirect_uris` list key inside the `web` dictionary, causing flow verification to fail.
    2.  **Domain/Origin Mismatch (PKCE loss)**: When the user accesses the app via `http://127.0.0.1:8000`, the signed session cookie `pos_server_session` is set on that origin. In `calendar_authorize`, `request.session["google_oauth_code_verifier"]` is set. The redirect URI is set to `http://localhost:8000/api/calendar/callback`. The browser treats `127.0.0.1` and `localhost` as different domains. When Google redirects to `localhost:8000`, the browser does not send the session cookie set on `127.0.0.1`. The callback endpoint finds `code_verifier = None` and raises an HTTP 400 error.
    3.  **Blocking CLI server on backend**: If `gcal_client` is not injected (which is the case when `token.json` is missing), `build_context_snapshot` instantiates a new `GoogleCalendarClient()` unconditionally. When `list_events` is called, it triggers `get_calendar_credentials()`. Because `credentials.json` exists but `token.json` does not, it tries to run the CLI `InstalledAppFlow` and runs `flow.run_local_server(port=0, open_browser=True)`. This blocks the server thread and hangs the web application.
    4.  **Field mismatch**: `calendar_status` attempts to extract the user email using `token_data.get("client_email") or token_data.get("email")` from the token file. Google user credentials tokens do not store the email address in these fields.

---

### S4: LLM Calls Do Not Respond / Hang

*   **Exact Failure Points**:
    1.  Environment guard in [deps.py:L116-L117](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/api/deps.py#L116-L117).
    2.  Synchronous ML pipeline blocking in [local_provider.py:L89](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/llm/local_provider.py#L89).
*   **Observed Behavior**: Recommendation queries load immediately but show no qualitative agent reasoning (always returning empty adjustments or fallback text). If using the local LLM, the API server hangs and times out.
*   **Why it Happens**:
    1.  **Silent Disablement in Dev Mode**: The dependency injection resolver `get_llm_provider` contains:
        ```python
        if settings.ENV.lower() == "development":
            return None
        ```
        Since the default environment is `development`, this returns `None`. When the agents run, they catch the `None` provider and fallback to deterministic scoring, making zero calls to OpenRouter.
    2.  **False-Positive Self-Test**: The setup self-test (`verify_llm_connection.py`) imports `get_provider()` directly from `factory.py`, which does not check `settings.ENV`. The self-test passes, but the running API app remains disabled.
    3.  **Event Loop Starvation**: In `LocalModelProvider.complete`, the model pipeline runs synchronously: `result = pipe(prompt, ...)`. This blocks the entire async thread for seconds or minutes, starving the event loop and hanging other requests.

---

## Cross-Cutting Integrity Findings

1.  **Committed Secrets & Ignore Rules**:
    *   No active secrets are tracked in Git. Sensitive files like `.env`, `secrets/credentials.json`, and `secrets/token.json` are listed in `.gitignore`.
2.  **Configuration Settings Drift**:
    *   Most parameters in [settings.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/src/personal_os/config/settings.py) align with `.env.example`, but there are no defaults or descriptions in `.env.example` for the prioritization weights (`PRIORITY_WEIGHT_URGENCY`, `PRIORITY_WEIGHT_IMPORTANCE`, etc.) or neglect thresholds.
3.  **Lint and Type-Check Cleanliness**:
    *   **Ruff**: Found **22 errors** relating to unsorted imports (`I001`), unused imports (`F401`), and unused local variables.
    *   **Mypy**: Found **3 type errors** due to unused `# type: ignore` comments in `deps.py` and `calendar.py`.
4.  **Skipped Migration Tests**:
    *   `test_alembic_migrations_lifecycle` in [test_migrations.py](file:///c:/Users/ghana/OneDrive/Desktop/Personal%20OS/tests/integration/test_migrations.py) tries to create a synchronous DB connection via `create_engine("postgresql://...")`. Because the project dependencies (`pyproject.toml`) only include `asyncpg` and lack `psycopg2`, this throws a `ModuleNotFoundError` and is silently skipped.

---

## Prioritized Action Punch List

Every item below must be addressed to conform to the original specifications and fix the user-reported symptoms.

### Phase 1: Security & Setup Fixes
1.  **[RESOLVED] [SECURITY] [BUG] Reset Password Logic in Setup**: Modify `setup_local.py` so that if `APP_PASSWORD_HASH` in `.env` matches the hardcoded default or template hash, it prompts the user or generates a new random password, rather than silently skipping password setup.
2.  **[RESOLVED] [BUG] Missing Redirect URIs**: Update the `secrets/credentials.json` template or validation to require the `redirect_uris` array inside the `"web"` dict to match the redirect URL.

### Phase 2: Core API & DB Stability
3.  **[RESOLVED] [BUG] Task Creation Test Assertions**: Replace `assert res.status_code in (201, 422, 500)` in `tests/integration/test_api.py` with `assert res.status_code == 201` to prevent CI from passing when the database fails.
4.  **[RESOLVED] [DESIGN DRIFT] Database Engine Lifecycle**: Move engine and `AsyncSessionLocal` instantiation in `src/personal_os/db/base.py` to an application startup hook or lifespan event handler so that connectivity drops at startup do not brick the engine.
5.  **[RESOLVED] [SPEC GAP] Duplicate Database Dependencies**: Consolidate `get_db` so that all files use the dependency defined in `src/personal_os/api/deps.py` to prevent session and configuration drift.

### Phase 3: Agentic Reasoning & LLM Integrity
6.  **[RESOLVED] [BUG] Silent LLM Disablement**: Remove `if settings.ENV.lower() == "development": return None` from `src/personal_os/api/deps.py`. The LLM provider choice should be driven solely by the `LLM_PROVIDER` setting.
7.  **[RESOLVED] [BUG] Synchronous Event Loop Starvation**: Wrap the local LLM pipeline execution in `src/personal_os/llm/local_provider.py` using `asyncio.to_thread` or an executor pool to prevent blocking the async event loop.
8.  **[RESOLVED] [BUG] Decision Engine Score Fallthrough**: Update `calculate_importance_score` in `src/personal_os/reasoning/decision_engine.py` to explicitly map the `"critical"` priority to `1.0` (or `1.2`), resolving the fallthrough to `0.5`.

### Phase 4: Google Calendar OAuth Integration
9.  **[RESOLVED] [BUG] OAuth Origin / Session Cookie Mismatch**: Update `GOOGLE_OAUTH_REDIRECT_URI` configuration and instructions to ensure both the frontend login origin and the redirect callback URI consistently use either `127.0.0.1` or `localhost` to prevent cookie loss.
10. **[RESOLVED] [BUG] Hanging CLI Flow in Background**: Modify `build_context_snapshot` in `src/personal_os/memory/context_builder.py` to check if `token.json` is missing or if calendar integration is disabled before attempting to query events. If the token is missing, it should default to empty events and bypass the client instantiation instead of launching the CLI server.
11. **[RESOLVED] [BUG] Client Email Parse Error**: Update `calendar_status` in `src/personal_os/api/calendar.py` to read the user email dynamically from Google's UserInfo API or display it accurately using token metadata.

### Phase 5: Build, Test, & Docs
12. **[RESOLVED] [SPEC GAP] Missing Preferences CRUD**: Implement FastAPI REST endpoints in `src/personal_os/api/` to allow complete CRUD operations for the `UserPreference` model.
13. **[RESOLVED] [SPEC GAP] Missing Metrics Endpoint**: Implement the `/metrics` endpoint in `src/personal_os/main.py` exposing Prometheus metrics.
14. **[RESOLVED] [SPEC GAP] Missing Backup/Restore Docs**: Create backup and restore documentation outlining database and state storage procedures.
15. **[RESOLVED] [SPEC GAP] Missing psycopg2 Dependency**: Add `psycopg2-binary` or a compatible driver to dev dependencies in `pyproject.toml` so that the Alembic migration lifecycle test is not skipped.
16. **[RESOLVED] [DESIGN DRIFT] CI Test Coverage Scope**: Update `.github/workflows/ci.yml` to include `api/`, `agents/`, and `reasoning/` packages in the test coverage threshold calculation.
17. **[RESOLVED] [BUG] Ruff Linter Errors**: Resolve the 22 linter errors identified by `ruff check .`.
18. **[RESOLVED] [BUG] Mypy Type Violations**: Fix the 3 type violations and remove the unused `# type: ignore` comments.
19. **[RESOLVED] [DESIGN DRIFT] Clean Up Unused TODOs**: Remove the 9 `ZOOM_OUT_TODO` variables from the source code.
20. **[RESOLVED] [BUG] Deprecated Redis close() Call**: Replace `await self._client.close()` in `short_term_store.py` with `await self._client.aclose()` to clear deprecation warnings.

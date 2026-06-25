# Personal OS

Personal OS is an agentic AI chief-of-staff system whose sole purpose is to answer one question for the user, continuously: **"What should I focus on right now?"** 
It is explicitly NOT a todo app, a calendar, or a note-taking application; rather, it is a unified reasoning and prioritization assistant that synthesizes calendar events, tasks, goals, deadlines, commitments, and historical behavioral outcomes into explainable focus recommendations.

---

## Documentation Index

- [Getting Started](GETTING_STARTED.md)
- [Architecture](ARCHITECTURE.md)
- [Reasoning](REASONING.md)
- [Roadmap](ROADMAP.md)
- API docs: run the app and open [http://localhost:8000/api/docs](http://localhost:8000/api/docs)

---

## Technical Features Scaffolding
- **Multi-Provider LLM Abstraction Layer**: Interface-driven support for OpenRouter, local Ollama servers, and Hugging Face local pipelines, switchable purely via configuration.
- **Async Database & Vector Schema**: SQLAlchemy 2.0 async models mapping tasks, goals, commitments, calendar caches, user preferences, historical outcomes, and long-term memory containing configured `pgvector` vector embedding sizes.
- **Short-Term Context Cache**: Redis-backed working memory entries using non-blocking asyncio clients.
- **Google Calendar Integration**: OAuth2 client credentials parsing and token refreshing flow, exposing raw event reading APIs.
- **Local Dev & CI**: Multi-stage Dockerized containers, shell bootstrap scripts, and full GitHub Actions linting (Ruff), type-checking (Mypy), and Pytest coverage enforcement.

---

## Quick Start Setup

Use the one-command local setup. It configures `.env`, copies Google credentials, starts Docker services, runs migrations, verifies LLM/embedding providers, and launches the app.

Windows PowerShell:

```powershell
.\scripts\setup_local.ps1 --openrouter-key "sk-or-your-key" --google-credentials "$env:USERPROFILE\Downloads\client_secret_XXXX.apps.googleusercontent.com.json"
```

macOS, Linux, or WSL:

```bash
./scripts/setup_local.sh --openrouter-key "sk-or-your-key" --google-credentials "$HOME/Downloads/client_secret_XXXX.apps.googleusercontent.com.json"
```

Google OAuth still requires one manual consent click in the browser. If your OAuth client does not list `http://localhost:8000/api/calendar/callback` as an Authorized Redirect URI, the setup script will tell you exactly what to add in Google Cloud Console.

For the complete linear flow, see [GETTING_STARTED.md](GETTING_STARTED.md).

---

## LLM Provider Configuration
You can switch the active LLM provider choice purely from the `.env` file configuration (requires no code changes):

```env
# Choose between: openrouter | ollama | local
LLM_PROVIDER=openrouter

# 1. OpenRouter Configuration
OPENROUTER_API_KEY=your-api-key
OPENROUTER_MODEL=openai/gpt-oss-20b:free

# 2. Ollama Configuration
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.1

# 3. Local Model Configuration (Hugging Face pipeline)
LOCAL_MODEL_PATH=models/llama-3-8b-instruct.Q4_K_M.gguf
```

OpenRouter chat uses an ordered free-model fallback chain. If the configured free model is rate-limited or unavailable, the provider automatically tries the next known free model.

Embeddings run locally with `sentence-transformers` because OpenRouter's free tier does not reliably cover embedding endpoints. This costs nothing, needs no extra API key, and uses `VECTOR_DIMENSION=384` for `all-MiniLM-L6-v2`.

---

## Google Calendar API Credentials
To retrieve calendar events, download your desktop application OAuth client secrets from the Google Cloud Console:
1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Create or select a project and enable the **Google Calendar API**.
3. Configure the **OAuth Consent Screen** (publishing status: Testing, user type: External).
4. Go to **Credentials**, click **Create Credentials** -> **OAuth client ID**.
5. Select application type **Web application** or **Desktop App**, name it, and download the JSON file.
6. The setup script will find the downloaded `client_secret_*.apps.googleusercontent.com.json` file in Downloads or accept it through `--google-credentials`.

The app caches user OAuth tokens under `secrets/token.json` (gitignored).

---

## Quality Control & Testing

### Run Tests
```bash
# Runs the full unit and integration test suite
poetry run pytest

# Run tests with code coverage check
poetry run pytest --cov=src/personal_os/llm --cov=src/personal_os/db --cov=src/personal_os/memory --cov-report=term-missing
```

### Linters & Type Checkers
```bash
# Format check
poetry run ruff format .

# Lint check
poetry run ruff check .

# Static type check
poetry run mypy src
```

---

## Running Context Synthesis & CLI Snapshot

Personal OS compiles working memory snapshots of the user's upcoming events, conflicts, free focus hours, tasks, goals, and semantically matching long-term memories.

### Generating a Context Snapshot (CLI)
You can run the CLI context snapshot tool to output a clean, formatted text snapshot of your schedule, tasks, goals, and memories.

```bash
# Generate context snapshot for today (1-day lookahead window)
poetry run python scripts/build_context_snapshot.py --range today

# Generate context snapshot for the week (7-day lookahead window)
poetry run python scripts/build_context_snapshot.py --range week
```

### Seeding Test Data for Synthesis
To seed PostgreSQL with dummy goals, tasks, commitments, and historical outcomes to preview synthesis functionality:
1. Ensure the PostgreSQL container is running:
   ```bash
   docker compose up -d db
   ```
2. Run the migrations to prepare the database schema:
   ```bash
   poetry run alembic upgrade head
   ```
3. Run the integration test suite, which automatically spins up mock databases and seeds sample entities (calendar events, tasks, goals, commitments, memories) to verify correctness:
   ```bash
   poetry run pytest -v tests/integration/test_context_builder.py
   ```
   
   > [!NOTE]
   > The synthesis layer will gracefully catch connection failures and run in offline/fallback mode (using empty collections or safe defaults) if Redis, PostgreSQL, or Google Calendar credentials are not currently reachable on the host.

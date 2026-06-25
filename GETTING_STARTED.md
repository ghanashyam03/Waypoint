# Getting Started with Personal OS

These steps take you from a fresh clone to a running Personal OS dashboard.

## Prerequisites

*   Docker Desktop, running
*   Python 3.12+
*   Poetry
*   An OpenRouter API key
*   A Google Calendar OAuth client JSON downloaded from Google Cloud Console

## Setup

On Windows, run the PowerShell script from PowerShell:

```powershell
.\scripts\setup_local.ps1 --openrouter-key "sk-or-your-key" --google-credentials "$env:USERPROFILE\Downloads\client_secret_XXXX.apps.googleusercontent.com.json"
```

On macOS, Linux, or WSL:

```bash
./scripts/setup_local.sh --openrouter-key "sk-or-your-key" --google-credentials "$HOME/Downloads/client_secret_XXXX.apps.googleusercontent.com.json"
```

If you omit `--google-credentials`, the script searches your Downloads folder for `client_secret_*.apps.googleusercontent.com.json` and asks before using it. If you omit `--openrouter-key`, the script prompts once and masks the input.

The script installs dependencies, generates `.env`, copies Google credentials, starts Postgres/Redis in Docker, runs migrations, verifies OpenRouter and local embeddings, and prepares the configuration.

## Start the Application

Start the FastAPI application by running:

```bash
.venv\Scripts\python -m uvicorn personal_os.main:app --host 127.0.0.1 --port 8000
```
(On macOS/Linux/WSL, replace `.venv\Scripts\python` with `.venv/bin/python`).

## Account Creation & Setup (First-Run)

1.  Open your browser and navigate to **`http://localhost:8000`**.
    *   *Note: You must access the application via `localhost` and NOT `127.0.0.1`. Accessing via `127.0.0.1` will block Google OAuth callbacks due to cookie domain restrictions.*
2.  Since no account exists yet, you will be automatically shown the **Setup Account** screen.
3.  Enter your desired username and a password (at least 8 characters long).
4.  Click **Create Account & Sign In**. This will securely hash your password using bcrypt and save your profile locally in `secrets/user.json`.
5.  Subsequent visits to the app will show a normal **Sign In** screen.

## Connecting Google Calendar

1.  Once logged in, click the **Connect Calendar** chip in the dashboard header.
2.  Google requires one human approval click. You will be redirected to the secure Google Consent screen.
3.  Complete the flow. Google will redirect you back to `http://localhost:8000/api/calendar/callback`, where the token is verified using PKCE, saved to `secrets/token.json`, and the calendar sync goes live.

*   *Note: Ensure `http://localhost:8000/api/calendar/callback` is registered under "Authorized Redirect URIs" for your Web Client ID in the Google Cloud Console.*

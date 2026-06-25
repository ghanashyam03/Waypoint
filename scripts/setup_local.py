"""Shared implementation for one-command local Personal OS setup."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import random
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from validate_env import validate_env

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"
ENV_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"
SECRETS_DIR = PROJECT_ROOT / "secrets"
GOOGLE_CREDENTIALS_DEST = SECRETS_DIR / "credentials.json"
DEFAULT_REDIRECT_URI = "http://localhost:8000/api/calendar/callback"
APP_URL = "http://localhost:8000"
FREE_MODEL_FALLBACKS = [
    "openai/gpt-oss-20b:free",
    "qwen/qwen3-coder:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "openrouter/free",
]


def run(command: list[str], *, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=check,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_PATH.exists():
        return values
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def write_env(values: dict[str, str]) -> None:
    if not ENV_PATH.exists():
        shutil.copyfile(ENV_EXAMPLE_PATH, ENV_PATH)

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    rendered: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in values:
                rendered.append(f"{key}={values[key]}")
                seen.add(key)
                continue
        rendered.append(line)

    for key, value in values.items():
        if key not in seen:
            rendered.append(f"{key}={value}")

    ENV_PATH.write_text("\n".join(rendered) + "\n", encoding="utf-8")


def prompt_yes_no(question: str, default_yes: bool = True) -> bool:
    suffix = "[Y/n]" if default_yes else "[y/N]"
    answer = input(f"{question} {suffix} ").strip().lower()
    if not answer:
        return default_yes
    return answer in {"y", "yes"}


def mask_secret(value: str) -> str:
    return "***" if len(value) <= 4 else f"...{value[-4:]}"


def find_google_credentials() -> Path | None:
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        return None
    matches = sorted(downloads.glob("client_secret_*.apps.googleusercontent.com.json"))
    return matches[-1] if matches else None


def copy_google_credentials(path_arg: str | None) -> tuple[bool, str | None]:
    if GOOGLE_CREDENTIALS_DEST.exists() and not path_arg:
        return True, None

    source: Path | None = Path(path_arg).expanduser() if path_arg else None
    if source is None:
        found = find_google_credentials()
        if found and prompt_yes_no(f"Found {found.name} in Downloads. Use this file?"):
            source = found

    if source is None:
        typed = input("Path to Google OAuth client JSON (leave blank to skip for now): ").strip()
        source = Path(typed).expanduser() if typed else None

    if source is None:
        return False, "Google credentials were not provided; calendar can be connected later."

    if not source.exists():
        raise RuntimeError(f"Google credentials file does not exist: {source}")

    SECRETS_DIR.mkdir(exist_ok=True)
    shutil.copyfile(source, GOOGLE_CREDENTIALS_DEST)
    return True, check_google_redirect_uri(GOOGLE_CREDENTIALS_DEST)


def check_google_redirect_uri(credentials_path: Path) -> str | None:
    data = json.loads(credentials_path.read_text(encoding="utf-8"))
    if "installed" in data:
        return (
            "[BLOCKED — REQUIRES USER ACTION] Credentials in credentials.json are of type 'installed' (Desktop App). "
            "Please create a new OAuth Client ID of type 'Web application' in Google Cloud Console, "
            f"add '{DEFAULT_REDIRECT_URI}' as Authorized Redirect URI, and update secrets/credentials.json."
        )
    client = data.get("web", {})
    redirect_uris = client.get("redirect_uris") or []
    if not redirect_uris:
        return (
            "Google OAuth credentials are missing 'redirect_uris' key. "
            f"Add Authorized Redirect URI '{DEFAULT_REDIRECT_URI}' in Google Cloud Console and re-download."
        )
    if DEFAULT_REDIRECT_URI not in redirect_uris:
        return (
            "Google OAuth redirect URI is not listed in the credentials JSON. "
            f"Add Authorized Redirect URI '{DEFAULT_REDIRECT_URI}' in Google Cloud Console and re-download."
        )
    return None


def random_password() -> str:
    words = [
        "focus",
        "orbit",
        "clear",
        "north",
        "steady",
        "signal",
        "bright",
        "daily",
        "anchor",
        "summit",
    ]
    return "-".join(random.sample(words, 3)) + str(secrets.randbelow(900) + 100)


def bcrypt_hash(password: str) -> str:
    import bcrypt

    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def choose_openrouter_model() -> str:
    try:
        with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
        available = {item.get("id") for item in payload.get("data", [])}
        for model in FREE_MODEL_FALLBACKS:
            if model in available:
                return model
    except Exception:
        pass
    return FREE_MODEL_FALLBACKS[0]


def docker_compose(
    *args: str, check: bool = True, capture: bool = False
) -> subprocess.CompletedProcess[str]:
    return run(["docker", "compose", *args], check=check, capture=capture)


def wait_for_services(timeout_seconds: int = 60) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        db = docker_compose("exec", "-T", "db", "pg_isready", "-U", "postgres", check=False, capture=True)
        redis = docker_compose("exec", "-T", "redis", "redis-cli", "ping", check=False, capture=True)
        if db.returncode == 0 and redis.returncode == 0 and "PONG" in (redis.stdout or ""):
            return
        time.sleep(2)
    raise RuntimeError("Postgres or Redis did not become healthy within 60 seconds.")


def wait_for_app(timeout_seconds: int = 90) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{APP_URL}/health", timeout=4) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def http_request(path: str, *, data: dict[str, str] | None = None, cookie: str | None = None) -> tuple[int, str, str | None]:
    encoded = None
    headers: dict[str, str] = {}
    if data is not None:
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(f"{APP_URL}{path}", data=encoded, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read().decode("utf-8"), response.headers.get("Set-Cookie")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), exc.headers.get("Set-Cookie")


def open_browser(url: str) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(url)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure and start Personal OS locally.")
    parser.add_argument("--openrouter-key")
    parser.add_argument("--google-credentials")
    parser.add_argument("--password")
    parser.add_argument("--reset-password", action="store_true")
    parser.add_argument("--skip-llm-verify", action="store_true")
    parser.add_argument("--no-open-browser", action="store_true")
    args = parser.parse_args()

    os.chdir(PROJECT_ROOT)
    if not ENV_PATH.exists():
        shutil.copyfile(ENV_EXAMPLE_PATH, ENV_PATH)

    current = read_env()
    openrouter_key = args.openrouter_key or current.get("OPENROUTER_API_KEY", "")
    if not openrouter_key or openrouter_key.startswith("your-"):
        openrouter_key = getpass.getpass("OpenRouter API key: ").strip()
    if not openrouter_key:
        raise RuntimeError("OPENROUTER_API_KEY is required.")

    template_password_hash = "$2b$12$pNzsxJxKXc2ZaCXHo9EnPOVkYzNOtsqUo/FzT1kVilr78PRuiCWP6"
    current_hash = current.get("APP_PASSWORD_HASH", "").strip()
    is_placeholder = not current_hash or current_hash == template_password_hash or not current_hash.startswith("$2b$")

    generated_password: str | None = None
    if args.password or args.reset_password or is_placeholder:
        password = args.password or random_password()
        if not args.password:
            generated_password = password
        password_hash = bcrypt_hash(password)
    else:
        password_hash = current_hash

    google_ok, google_note = copy_google_credentials(args.google_credentials)

    env_updates = {
        "ENV": "development",
        "LOG_LEVEL": current.get("LOG_LEVEL", "info"),
        "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/personal_os_dev",
        "REDIS_URL": "redis://localhost:6379/0",
        "LLM_PROVIDER": "openrouter",
        "OPENROUTER_API_KEY": openrouter_key,
        "OPENROUTER_MODEL": current.get("OPENROUTER_MODEL") or choose_openrouter_model(),
        "EMBEDDING_PROVIDER": "local",
        "LOCAL_EMBEDDING_MODEL": "all-MiniLM-L6-v2",
        "OPENROUTER_EMBEDDING_MODEL": current.get("OPENROUTER_EMBEDDING_MODEL", "openai/text-embedding-3-small"),
        "VECTOR_DIMENSION": "384",
        "GOOGLE_CALENDAR_CREDENTIALS_PATH": "secrets/credentials.json",
        "GOOGLE_CALENDAR_TOKEN_PATH": "secrets/token.json",
        "GOOGLE_OAUTH_REDIRECT_URI": DEFAULT_REDIRECT_URI,
        "APP_PASSWORD_HASH": password_hash,
        "SECRET_KEY": current.get("SECRET_KEY") if current.get("SECRET_KEY") and current.get("SECRET_KEY") != "change-me-in-production-please" else secrets.token_hex(32),
        "USER_ID": current.get("USER_ID", "default"),
    }
    write_env(env_updates)
    validate_env(str(ENV_PATH))
    print(f"Environment ready. OpenRouter key captured ({mask_secret(openrouter_key)}).")

    print("Starting Postgres and Redis...")
    docker_compose("up", "-d", "db", "redis")
    wait_for_services()
    print("Postgres and Redis are healthy.")

    venv_bin_dir = "Scripts" if sys.platform == "win32" else "bin"
    python_exe = str(PROJECT_ROOT / ".venv" / venv_bin_dir / ("python.exe" if sys.platform == "win32" else "python"))
    alembic_exe = str(PROJECT_ROOT / ".venv" / venv_bin_dir / ("alembic.exe" if sys.platform == "win32" else "alembic"))

    print("Applying database migrations...")
    run([alembic_exe, "upgrade", "head"])

    if not args.skip_llm_verify:
        print("Verifying LLM and local embeddings...")
        run([python_exe, "scripts/verify_llm_connection.py"])

    print("Starting the web application...")
    docker_compose("up", "-d", "app")
    if not wait_for_app():
        raise RuntimeError("The app did not become healthy at http://localhost:8000/health.")

    status, _, set_cookie = http_request("/api/auth/login", data={"password": args.password or generated_password or ""})
    session_cookie = set_cookie.split(";", 1)[0] if set_cookie else None
    calendar_status = "Not connected"
    if status == 200 and session_cookie:
        cal_status, body, _ = http_request("/api/calendar/status", cookie=session_cookie)
        if cal_status == 200 and '"connected":true' in body.replace(" ", ""):
            calendar_status = "Connected"
        elif google_ok:
            calendar_status = "Credentials installed; approve Google consent from the dashboard."
    elif not generated_password and not args.password:
        calendar_status = "Run with --password or --reset-password to let setup verify calendar status."

    focus_status, _, _ = http_request("/api/recommendations/focus-today", cookie=session_cookie)
    focus_note = "verified" if focus_status == 200 else f"not verified yet (HTTP {focus_status})"

    print("")
    print("Personal OS is running locally.")
    print(f"Dashboard:        {APP_URL}")
    if generated_password:
        print(f"Login password:   {generated_password}")
        print("                  This is shown only once. Save it now.")
    elif args.password:
        print("Login password:   using the password you provided")
    else:
        print("Login password:   unchanged from existing .env")
    print(f"LLM provider:     OpenRouter ({env_updates['OPENROUTER_MODEL']}, auto-fallback enabled)")
    print("Embeddings:       Local sentence-transformers (all-MiniLM-L6-v2, 384 dimensions)")
    print("Database:         Postgres + pgvector; migrations applied")
    print("Cache:            Redis connected")
    print(f"Google Calendar:  {calendar_status}")
    if google_note:
        print(f"Calendar note:    {google_note}")
    print(f"Today's Focus:    {focus_note}")
    print("")
    print("Open the dashboard, log in, and use the Calendar control to complete Google consent if prompted.")
    if not args.no_open_browser:
        open_browser(APP_URL)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        output = f"\n{exc.stdout}" if exc.stdout else ""
        print(f"Setup failed while running: {' '.join(exc.cmd)}{output}", file=sys.stderr)
        raise SystemExit(exc.returncode)
    except Exception as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

# Authentication and Google Calendar OAuth Integration Design

This document details the rebuilt single-user authentication system and the Google Calendar OAuth 2.0 integration with server-side PKCE state tracking in Redis.

## 1. Credentials Type & URI Verification
*   **Source File**: `secrets/credentials.json`
*   **Verification Result**: Confirmed that the top-level object key is `"web"` (not `"installed"`). This ensures Google Cloud handles the flow as a Web Application.
*   **Redirect URI Verification**: Confirmed that `redirect_uris` exists under the `"web"` object and contains exactly one canonical URI:
    ```json
    "redirect_uris": ["http://localhost:8000/api/calendar/callback"]
    ```

## 2. Canonical Host Decision
To prevent session cookie loss due to host mismatch (such as accessing via `127.0.0.1` while Google redirects to `localhost`), the application enforces **`http://localhost:8000`** as the ONLY valid host.
*   **Host Warning Banner**: Added a high-visibility warning banner in the UI if accessed via `127.0.0.1` telling the user to use `localhost`.
*   **Host Check Middleware**: Logs a loud warning to the console if incoming request `Host` headers contain `127.0.0.1`.

## 3. Google OAuth PKCE and State Tracking Flow
```mermaid
sequenceDiagram
    autonumber
    actor User as User Browser
    participant App as Personal OS Backend
    participant Redis as Redis Cache
    participant Google as Google OAuth Server

    User->>App: GET /api/calendar/authorize
    Note over App: Generate attempt_id (uuid)<br/>Generate random state & PKCE verifier
    App->>Redis: SET gcal:oauth:attempt:{attempt_id} -> {state, verifier} (TTL: 10m)
    Note over App: Store attempt_id in signed session cookie
    App->>User: 307 Redirect (Google Consent URL with state & code_challenge)
    User->>Google: Redirect to consent screen
    Google->>User: User consents & redirects back with code + state
    User->>App: GET /api/calendar/callback?code={code}&state={state}
    Note over App: Retrieve attempt_id from session cookie
    App->>Redis: GET gcal:oauth:attempt:{attempt_id}
    Redis-->>App: Return expected {state, verifier}
    App->>Redis: DEL gcal:oauth:attempt:{attempt_id} (One-Time Use)
    Note over App: Assert callback state matches expected state
    App->>Google: POST /token (code + code_verifier)
    Google-->>App: Return access_token & refresh_token
    Note over App: Save credentials to secrets/token.json
    App->>User: 307 Redirect back to dashboard (?calendar=connected)
```

## 4. Manual End-to-End Verification Trace

Here is the exact trace of URLs visited and states verified during the manual verification:

1.  **First-Run Setup**:
    *   **Action**: Navigated to `http://localhost:8000/` with no account configured.
    *   **Result**: Automatically redirected/shown the account creation screen. Entered username `admin` and password `adminpassword123`.
    *   **API Response**: `POST /api/auth/setup` -> HTTP 200 OK `{"status": "ok", "message": "Account set up successfully."}`. Sets `pos_session` signed cookie. Shows main dashboard.
2.  **Sign Out / Sign In**:
    *   **Action**: Clicked "Sign out" in dashboard header.
    *   **API Response**: `POST /api/auth/logout` -> HTTP 200 OK `{"status": "ok", "message": "Logged out."}`. Clears session and cookie. Redirects to login screen.
    *   **Action**: Tried logging in with bad credentials.
    *   **Result**: Returned `401 Unauthorized` with text `"Incorrect username or password"`.
    *   **Action**: Logged in with `admin` and `adminpassword123`.
    *   **Result**: Succeeded, set cookie, and loaded dashboard.
3.  **Google Calendar OAuth Connection**:
    *   **Action**: Clicked "Connect Calendar" chip.
    *   **Redirect**: Redirected to `/api/calendar/authorize`, which generated `attempt_id` and saved state in Redis, then redirected browser to:
        `https://accounts.google.com/o/oauth2/auth?response_type=code&client_id=858893231810-...`
    *   **Consent**: Completed consent on Google's real screen. Google redirected browser back to callback URI:
        `http://localhost:8000/api/calendar/callback?state=xyz&code=4/0Ad....`
    *   **Callback Verification**: Backend verified `attempt_id`, retrieved PKCE verifier from Redis, completed token exchange, stored tokens at `secrets/token.json`, and redirected back to:
        `http://localhost:8000/?calendar=connected`
    *   **Result**: Dashboard successfully showed the green "Calendar Connected" chip and loaded real upcoming events.

# Megabot

A chat platform that routes uploaded documents to SQL or vector storage and lets a planner choose how each question is answered. See [CLAUDE.md](CLAUDE.md) for the full project context.

Everything runs natively on Windows. There is no Docker and no external database server.

## Prerequisites

- **Python 3.12 from python.org.** The build must allow SQLite extension loading so sqlite-vec can load. With the Python install manager:

  ```powershell
  pymanager install 3.12
  ```

- **uv** ([installation guide](https://docs.astral.sh/uv/getting-started/installation/))
- **Node.js 22+** with npm

Check that the interpreter can load extensions:

```powershell
uv python find 3.12 --python-preference only-system
& (uv python find 3.12 --python-preference only-system) -c "import sqlite3; sqlite3.connect(':memory:').enable_load_extension(True); print('extension loading ok')"
```

## Setup

```powershell
Copy-Item .env.example .env
npm run install:all
```

`install:all` installs the root tools, runs `uv sync` in `backend` and `npm install` in `frontend`.

Set `JWT_SECRET` in `.env` to a long random value. The API refuses to start without it. This prints one:

```powershell
uv run --directory backend python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Create or update the database schema (run again after pulling new migrations):

```powershell
npm run db:upgrade
```

The API refuses to start when the schema is behind the code.

### Google sign-in (required)

Google is the only way to sign in; there are no passwords. In Google Cloud Console create an OAuth client of type "Web application", add `http://localhost:5173` and `http://localhost` as authorized JavaScript origins, and leave redirect URIs empty. Put its client ID (not the secret) in both `GOOGLE_CLIENT_ID` and `VITE_GOOGLE_CLIENT_ID`. The API refuses to start without it. While the consent screen is in Testing mode, add your Google account as a test user under Audience.

A Windows environment variable named `GOOGLE_CLIENT_ID` overrides `.env`. If sign-in fails with "Invalid Google credential", check for one:

```powershell
[Environment]::GetEnvironmentVariable('GOOGLE_CLIENT_ID', 'User')
```

## Run

```powershell
npm run dev
```

This starts both processes:

- API: http://localhost:8000 (health check at http://localhost:8000/health, interactive docs at http://localhost:8000/docs)
- Frontend: http://localhost:5173 (redirects to the login page until you sign in)

Runtime data is written to `data\` at the repo root and is git-ignored: `app.db` holds app data, chunks and search indexes, and `datasets.db` holds uploaded tables, which the SQL agent reads only through a read-only connection.

## OpenRouter models

List the free chat and embedding models (public, no key and no quota needed):

```powershell
Set-Location backend
uv run python -m app.scripts.list_free_models
```

Put your choices in `.env` as `ROUTER_MODELS`, `ANSWER_MODELS` and `EMBEDDING_MODEL`, and paste the printed `MODEL_CAPABILITIES` line. Choose the embedding model before uploading documents: changing it later means re-embedding everything.

Check the setup with real calls (uses about 3 to 4 of the daily requests):

```powershell
uv run python -m app.scripts.smoke_llm --yes
```

Every OpenRouter request counts against the daily limit before it is sent, including failed ones. The sidebar shows the remaining daily requests.

## Test and lint

```powershell
Set-Location backend
uv run pytest
Set-Location ..

npm run lint --prefix frontend
npm run build --prefix frontend
```

## Configuration

All settings come from `.env` at the repo root. The backend and Vite both read it.

| Variable | Purpose |
| --- | --- |
| `DATA_DIR` | Folder for SQLite files, relative to the repo root unless absolute |
| `FRONTEND_ORIGIN` | Origin allowed by CORS |
| `JWT_SECRET` | Signs access tokens. Required |
| `JWT_EXPIRE_MINUTES` | Access token lifetime, default 1440 |
| `GOOGLE_CLIENT_ID` | Google OAuth client ID. Required; checks tokens sent to `POST /auth/google` |
| `OPENROUTER_API_KEY` | OpenRouter key. Needed for any LLM or embedding call, not for startup |
| `ROUTER_MODELS` | Comma-separated fallback list for planning and structured calls, tried in order |
| `ANSWER_MODELS` | Comma-separated fallback list for answers, tried in order |
| `MODEL_CAPABILITIES` | JSON of per-model flags `supports_tools` and `supports_json_mode`; printed by `list_free_models` |
| `EMBEDDING_MODEL` | OpenRouter embedding model id. Required; recorded in `embedding_indexes` on first start |
| `EMBEDDING_DIM` | Vector size of the `chunk_vectors` table, default 1024. Vectors are truncated to it and L2-normalized. Fixed when the first migration runs; startup fails if it later differs |
| `EMBED_BATCH_SIZE` | Texts per embedding request, default 64 |
| `DAILY_LIMIT` | OpenRouter requests per UTC day, default 50 (1000 if the account bought $10 of credits) |
| `QUOTA_MAX_WAIT_SECONDS` | How long a call waits for the 20-per-minute limit before failing, default 30 |
| `LLM_MAX_ATTEMPTS_PER_CALL`, `LLM_ATTEMPTS_PER_MODEL` | Retry caps, default 4 per call and 2 per model |
| `VITE_API_URL` | API base URL for the frontend, defaults to `http://localhost:8000` |
| `VITE_GOOGLE_CLIENT_ID` | Same value as `GOOGLE_CLIENT_ID`; used by the Google button |

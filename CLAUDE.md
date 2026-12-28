# CLAUDE.md

## Project

A chat platform. A user uploads documents; the system decides whether each document goes to a SQL store (tabular data) or a vector store (unstructured text), or both for hybrid files. At chat time, a planner decides whether to use retrieval at all, which retrieval to use, and which agent answers (direct chat, RAG, SQL, or course agent with custom tools). Every decision is visible to the user in a live reasoning trace panel.

## Stack (fixed)

### Frontend
- React + TypeScript + Vite
- Tailwind, shadcn/ui
- Zustand, TanStack Query
- Native fetch-based SSE streaming
- react-markdown
- React Flow for the trace graph

### Backend
- Python 3.12 (python.org build), FastAPI, Pydantic v2
- SQLAlchemy 2 (async, aiosqlite) + Alembic in batch mode
- LangGraph for orchestration
- sqlglot for SQL validation
- pymupdf for PDF parsing (Docling optional)
- pandas/openpyxl for tables
- spaCy (en_core_web_sm) for local entity extraction, no LLM calls

### Database
SQLite in WAL mode, three files under `data/`:
- `app.db`: app data, chunks, an FTS5 index, a sqlite-vec `vec0` table for embeddings, jobs, caches.
- `datasets.db`: uploaded tables named `ds_*`, opened by the SQL agent ONLY through a read-only connection.
- `checkpoints.db`: LangGraph `AsyncSqliteSaver`.

The sqlite-vec extension is loaded on every connection; startup fails loudly if it cannot be loaded.

### LLM and embeddings
- OpenRouter only for LLM calls, free models (ids ending in `:free`), through the OpenAI-compatible API.
- Embeddings run on this computer with `fastembed` (`EMBEDDING_PROVIDER=local`, no quota) or through a free OpenRouter model (`EMBEDDING_PROVIDER=openrouter`).
- Model ids live in config, never hardcoded.
- Decision models use the OpenRouter Decisions API, not chat completions. Free models only, ids in config.

### Runtime
- NO Docker, NO Celery, NO Redis, NO external database server.
- Everything runs natively on Windows: uv for the API, npm for the frontend, and one root npm script (concurrently) that starts both.

## Hard constraints

- **Rate limits.** OpenRouter free quota is 20 requests/minute and 50 requests/day (1000/day if the account bought $10 of credits). All free models share it. OpenRouter embedding calls count too; local embeddings do not. Design every feature to minimize LLM and embedding calls:
  - batch embeddings
  - cache embeddings by content hash
  - merge guard + routing + hints into one decision request; call the LLM planner only for query rewrites, low confidence, uncertain guard or failure
  - make optional LLM steps opt-in via config flags
- **No native tool calling by default.** Not every free model supports tool calling. Use structured JSON output with Pydantic validation and retry, not native tool calling, unless a config flag says the model supports it.
- **One embedding model per vector index.** Store model name and dimension on the index record and in the `vec0` table definition. Never mix vectors from different models.
- **Safe SQL.** Generated SQL must be SELECT-only, validated with sqlglot (sqlite dialect), and executed with the standard `sqlite3` module in a worker thread on a read-only connection to `datasets.db` (`mode=ro`, `PRAGMA query_only=ON`) with:
  - a sqlite3 authorizer that allows only SELECT and READ on the current user's `ds_` tables
  - a time limit enforced with `interrupt()`
  - a row limit
- **In-process background work.** An asyncio worker atomically claims a job from the jobs table inside a `BEGIN IMMEDIATE` transaction using `UPDATE ... RETURNING`. CPU-heavy work goes to a `ProcessPoolExecutor` (Windows uses spawn, so worker functions must be top-level, importable and picklable). The API runs as a single worker process.
- **User scoping.** Every user's data is scoped by `user_id` in every query.
- **Windows first.** Use `pathlib` for every path, never rely on shell-specific scripts, and give PowerShell commands in documentation.

## Code style

- No code comments anywhere. Use descriptive names and small functions instead.
- Type hints everywhere in Python, strict TypeScript on the frontend.
- Backend layout: `backend/app/{api,core,db,models,schemas,services,agents,ingestion,llm}`
- Frontend layout: `frontend/src/{components,features,hooks,lib,stores}`
- Runtime data lives in `data/` at the repo root and is git-ignored.
- Settings via pydantic-settings reading environment variables; secrets only in `.env`, never committed.
- Every endpoint has a Pydantic request and response model.

## Workflow rules for Claude Code

- Work on one phase at a time, exactly as the phase prompt says. Do not build ahead.
- Before writing code in a phase, show a short plan and wait for approval.
- After finishing, list what you built, how to run it, and how to verify it.
- Prefer boring, well-known libraries. If a library choice is not in the stack above, ask first.

## Commands

Fill in as they come to exist.

- Install everything (repo root): `npm run install:all`
- Apply database migrations (repo root): `npm run db:upgrade`
- Start API and frontend (repo root): `npm run dev`
- New migration (inside `backend`): `uv run alembic revision --autogenerate -m "message"`, then review it
- Backend tests (inside `backend`): `uv run pytest`
- Backend lint and types (inside `backend`): `uv run ruff check app tests`, `uv run mypy`
- List free OpenRouter models (inside `backend`): `uv run python -m app.scripts.list_free_models`
- List free decision models, no quota (inside `backend`): `uv run python -m app.scripts.list_decision_models`
- Evaluate the planning step, uses quota (inside `backend`): `uv run python -m app.scripts.eval_planner run --planner llm --yes --limit 20` (or `--planner decision`); progress is saved under `data/evals` and the same command resumes
- Report or rescore saved planner runs, no quota (inside `backend`): `uv run python -m app.scripts.eval_planner report ..\data\evals\planner-llm.jsonl ..\data\evals\planner-decision.jsonl`, `uv run python -m app.scripts.eval_planner rescore ..\data\evals\planner-decision.jsonl --llm-run ..\data\evals\planner-llm.jsonl --confidence 0.8`
- Switch the embedding model (inside `backend`, API stopped, `data\app.db` backed up): set the `EMBEDDING_*` values in `.env`, then `uv run python -m app.scripts.reembed --yes`; without `--yes` it only prints the plan; uses quota only when `EMBEDDING_PROVIDER=openrouter`
- Queue entity extraction for existing documents, needs `GRAPH_ENABLED=true` and the latest migration (inside `backend`): `uv run python -m app.scripts.backfill_entities`
- Evaluate graph retrieval offline, no quota (inside `backend`): `uv run python -m app.scripts.eval_graph`; compares normal top 8, normal top 11 and graph on the original and the held-out questions; test databases and the report go to `data/evals/graph`
- Same evaluation with real embeddings, uses quota (inside `backend`): `uv run python -m app.scripts.eval_graph --real-embeddings --yes`; prints the request count first and saves vectors in `data/evals/graph/embedding-cache` for reuse
- Smoke test real LLM calls, uses quota (inside `backend`): `uv run python -m app.scripts.smoke_llm --yes`
- Smoke test prompt injection against a real model, uses 1 or 2 requests (inside `backend`): `uv run python -m app.scripts.smoke_injection --yes`
- Frontend (inside `frontend`): `npm run lint`, `npm run build`, `npm run test` (Vitest; run it from a path with an uppercase drive letter, e.g. `Set-Location D:\megabotproject\frontend`, or Vitest loads twice and fails)
- End-to-end tests (inside `frontend`): `npm run test:e2e` (Playwright on the installed Chrome; starts its own API on port 8078 with `E2E_FAKE_LLM=true` and a dummy key, so no quota is spent, plus a preview on port 4178; test data goes to `data/e2e`)

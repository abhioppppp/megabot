# GenWorxBot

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

## Documents and ingestion

Upload files on the Documents page (PDF, DOCX, PPTX, TXT, MD, CSV, XLSX, JSON). Each upload is stored at `data\uploads\{user_id}\{document_id}\original.{ext}`, and a background worker inside the API process parses it into `parsed.json` plus `table_*.parquet` or `sheet_*.parquet` files in the same folder. Parsing runs in a separate process, so chat stays responsive. Uploading identical content again is reported as a duplicate; uploading a changed file with the same name creates a new version.

PDFs are parsed with PyMuPDF by default. To use Docling instead (it installs PyTorch, several GB):

```powershell
Set-Location backend
uv sync --group docling
```

then set `PARSER_BACKEND=docling`.

OCR is on by default and runs locally with RapidOCR (ONNX Runtime, no extra install, no API calls). It reads PDF pages that have almost no text layer, pictures on PowerPoint slides and images in Word documents. OCR text is stored with `"source": "ocr"` in `parsed.json`. Each image takes a few seconds on CPU, so a picture-heavy deck can take a minute or more to parse; `OCR_MAX_IMAGES` caps the work per document.

### Routing and storage

After parsing, each document is profiled (text amount, tables, how clean each table is) and routed by rules:

- **structured** (tables go to SQL): CSV, XLSX and JSON files with clean tables, or documents that are almost all table.
- **unstructured** (text goes to the vector store): documents with prose and no clean tables.
- **hybrid** (both): documents with clean tables and a lot of prose.

When the rules are less sure than `ROUTER_CONFIDENCE_THRESHOLD` (messy sheets, borderline documents) one router-model call decides. If that call fails, the rules' guess is kept and the reason says so. Confident documents use no LLM requests.

Tables are loaded into `data\datasets.db` as `ds_<document>_<n>` with their schema and sample rows recorded in `app.db`. Text is split into parent passages (about 1500 characters) and child chunks (about 400, with 50 characters of overlap); only children are embedded and full-text indexed. Embeddings are cached by content hash, so reindexing unchanged text makes no embedding requests. Messy tables in a text document are indexed as text instead of SQL.

Open a document on the Documents page to see why it was routed that way, its SQL tables with sample rows, chunk counts, the requests it spent and every ingestion step. You can force it to structured or unstructured there and reindex. A forced route is kept for later reindexes until you choose Automatic again.

If the daily OpenRouter quota runs out while a document is being embedded, the job waits until the quota resets instead of failing.

## Answer modes

The switch under the message box picks how GenWorxBot answers:

- **Auto** (the default) lets the planner decide for each message.
- **Chat** answers from the model alone.
- **Documents** answers from your uploaded text with citations.
- **Data** answers questions about your tables with SQL.
- **Tools** uses one of the registered tools.

Every mode other than Auto is a manual override and skips the planner.

## Automatic routing

In **Auto** mode each message goes through a LangGraph supervisor:

1. **Rules first, no model call.** Greetings and small talk go straight to chat, and so does everything when you have no documents, tables or tools.
2. **One planner call** (router model) checks the message is safe, rewrites it as a standalone question using the last few turns, and picks a route: `chat`, `rag` (documents), `sql` (data), `tool`, or `hybrid` with two or three of documents, data and tool. It sees a compact catalog of your documents, tables with their columns, and the registered tools with their input schemas. An invalid reply gets one repair attempt; if that fails too, keyword rules pick the route (aggregate words or a known column name mean data, otherwise documents if you have any, otherwise chat).
3. **Sanitizing, no model call.** Parts that cannot work are dropped with a reason: data without tables, documents without searchable documents, an unknown tool, or tool arguments that fail the tool's input model. One remaining part becomes that part's route; none means chat.
4. **The agents run.** A single route uses the existing agent, which writes the answer itself. For hybrid, the parts run concurrently; when the data part needs names found in the documents (`documents_first`), the document search runs first and its passages go into the SQL prompt. A part that fails is reported as unavailable; the others still answer.
5. **One final answer call** combines the passages (with citations), the query result (shown as a table with its SQL) and the tool output.

Typical cost: greetings 1 request; chat 2; documents 2 plus 1 embedding; data 3; tool 2; hybrid 3 plus 1 embedding. Every trace step, and a `plan` event with the full plan, the parts dropped and why, and whether the fallback was used, are streamed and saved in `trace_events`.

The conversation state of each thread is checkpointed in `data\checkpoints.db`, so follow-up questions such as "and by month?" are understood. Deleting a chat deletes its checkpoints.

Tools live in a registry (`backend\app\agents\tools`). Each tool has a name, a description, a Pydantic input model and an async handler, and its arguments are always validated before it runs. Only a placeholder `echo` tool is registered for now; new tools are added by registering them, without changes to the planner or the graph.

## Reasoning trace panel

The right-hand panel shows how each answer was produced. Toggle it with the **Trace** button or **Ctrl+.**; the choice is remembered. Below 1100 px wide it opens as a drawer, and below 768 px the sidebar is a drawer too.

- **Live:** while a reply streams, the panel follows the run from the SSE `trace` events.
- **History:** **View trace** under any answer loads its stored events from `GET /threads/{thread_id}/traces?message_id=...`, so past answers can be inspected after a reload.
- **Timeline:** one card per step, timed from the start of the run (mm:ss.mmm): the plan (intent, route, rewritten query, reason, safety, dropped parts), retrieval hits with their vector and keyword ranks and which were cited, the SQL with its validation result, rows and repairs, tool calls, and each LLM call with model, tokens, latency and requests spent.
- **Graph:** the supervisor graph (Planner, RAG, SQL, Tool, Chat, Synth). Nodes show running, done, error, skipped (with the reason) or not taken, and the path the run took is highlighted. Cache, Critic and Guard nodes appear only in runs where they acted.
- **Cost:** requests spent, tokens, time per node and the quota left after the run. Answers saved before cost tracking existed show "not recorded".

Each answer also gets a plan card above it (route, parts, reason and dropped parts) and source chips below it: teal for document passages, pink for the SQL query and amber for tool calls.

Every run ends with exactly one `run_summary` trace event. Every OpenRouter call made during a run, including embeddings, adds an `llm_call` event that counts its retries and fallbacks.

To try a mixed question, upload `samples\usa_presidents.pdf` and `samples\president_salaries.csv`, then ask in Auto mode: "list the presidents in the USA doc and the average salary of them".

## Answering from documents

Choose **Documents** to answer from your uploaded text. The scope menu next to the switch searches all of your documents or only the ones you tick. Only ready documents with text in the vector store can be chosen.

Each question runs a hybrid search over your own child chunks: a vector search (one embedding request, or none when the same question was embedded before) and an FTS5 keyword search (porter stemming, so "supplies" finds "supplied"; a possessive 's is dropped from query words), merged with reciprocal rank fusion. The best hits are swapped for their parent passages, duplicates are dropped, and the passages are trimmed to `RAG_CONTEXT_TOKENS` and sent as numbered sources with one answer-model request. If nothing relevant is found, GenWorxBot says so and makes no chat request.

Answers cite sources as superscript numbers. Hover a number to see the matching snippet; click it, or an entry in the **Sources** list under the answer, to read the whole passage with its file name and page. Citations are saved with the message.

`RERANK_WITH_LLM` and `GRADE_CHUNKS` each add one router-model request per question and are off by default.

After pulling this change, run `npm run db:upgrade` once: migration 0004 rebuilds the vector table partitioned by user and keeps every existing vector.

## Asking questions about your data

Choose **Data** to query the tables loaded from your CSV, Excel, JSON and hybrid documents. Each question goes through these steps:

1. **Schema linking** picks your most relevant tables by word overlap with the question, with no model call. If you have at most `SQL_LINK_ALL_COLUMNS` columns in total, every table is used.
2. **One model call** writes a single SQLite `SELECT`, given the tables' columns, types and sample values.
3. **Validation** with sqlglot accepts one SELECT (WITH and UNION are allowed) that reads only your own `ds_` tables. A missing `LIMIT` is added and a larger one is capped at `SQL_MAX_ROWS`.
4. **Execution** runs in a worker thread on a read-only connection to `data\datasets.db`. A SQLite authorizer allows only reads of your tables and a list of harmless functions, and the query is stopped after `SQL_TIMEOUT_SECONDS`.
5. If validation or execution fails, the exact error goes back to the model for up to `SQL_REPAIR_ATTEMPTS` corrections, and after that you get a clear failure message.
6. **A short streamed answer** states the result and names the tables. Set `SQL_SUMMARIZE=false` to skip it and show only the table.

A question costs 2 requests (plan and answer), 3 at most with a repair, and none if you have no tables. A question your tables cannot answer is declined after the single plan request, with a list of the tables you have. The answer shows the result as a sortable table, the SQL in a collapsible block with a copy button, and the tables used. Results with one text and one number column and at most 30 rows can be switched to a bar chart. The SQL, columns, the first 50 rows and the timing are saved with the message.

Chat can never change your data: the validator, the read-only connection and the authorizer each block writes on their own. To change a table, edit the file and upload it again.

After pulling this change, run `npm run db:upgrade` once to apply migration 0005 (saved query results on messages).

## Tools

The planner can call these read-only tools. Each one validates its arguments, stops after `TOOL_TIMEOUT_SECONDS`, and returns JSON shortened to `TOOL_OUTPUT_MAX_CHARACTERS`. A tool that fails or times out never stops the answer: the other parts still run and the answer says which part was unavailable. Every call shows as a Tool card in the trace panel with its arguments, a preview of the result and the duration. A tool question costs 2 requests (plan and answer); the tools themselves make no model calls.

| Tool | What it does |
| --- | --- |
| `calculator` | Evaluates arithmetic with `+ - * / // % **`, parentheses and `abs round min max sqrt`. Names, attributes and exponents above 100 are refused |
| `list_documents` | Lists your uploads with their type, status, and for tables the table name, columns and row count |
| `make_chart` | Groups one of your tables by a column and aggregates another (sum, avg, count, min, max) into a bar, line or pie chart. The model never writes SQL here: the table and columns are checked against your own tables and the query runs read-only with the usual row cap and time limit. The chart is saved with the message |
| `wikipedia_lookup` | Looks a topic up on English Wikipedia and shows the page as a source link. Only `https://en.wikipedia.org` is contacted. Wikipedia refuses clients without contact details, so the tool is registered only when `WIKIPEDIA_CONTACT` holds a URL or email it may use to reach you. Turn it off with `WIKIPEDIA_ENABLED=false` |

### GitHub through MCP (optional)

With `GITHUB_MCP_ENABLED=true` the API starts the GitHub MCP server as a local process at startup and registers the server tools named in `GITHUB_MCP_TOOLS`, prefixed with `github_`. No Docker is needed:

1. Download the `github-mcp-server` Windows binary from the GitHub releases of `github/github-mcp-server` and unzip it, for example to `C:	ools\github-mcp-server\`.
2. Create a fine-grained personal access token with read-only access to the repositories you want to ask about.
3. In `.env`:

   ```
   GITHUB_MCP_ENABLED=true
   GITHUB_MCP_COMMAND=C:\tools\github-mcp-server\github-mcp-server.exe
   GITHUB_MCP_ARGS=stdio,--read-only
   GITHUB_TOKEN=github_pat_...
   ```

4. Restart the API and open **Settings** (the gear next to your email). It shows Connected, Failed with the reason, or Disabled.

If the binary is missing, the token is rejected or startup fails, the API logs the reason, registers no GitHub tools and keeps running. The server's own error output goes to `data\github_mcp.log`. The token belongs to whoever runs the API, so every signed-in user can ask about the repositories it can read.

## Answer cache, critic, guard and memory

Four optional features trade a little setup for fewer requests or safer answers. All are off by default, so a fresh install behaves exactly as before. **Settings** lists every feature flag with the value the server is running with (`GET /settings/flags`).

### Answer cache (`CACHE_ENABLED`)

A question asked again gets the stored answer, citations, SQL result and chart instantly, and the run costs **zero requests**. The key is a SHA-256 of the normalized question (case, spacing and trailing punctuation ignored), your user id, the ids and versions of the ready documents in scope, and the chat mode. The lookup runs before the planner, so a hit skips planning, retrieval and generation; the trace shows a `cache_hit` card with the requests it saved.

Only clean answers are stored: no errors, not refused, not blocked by the guard, not marked ungrounded by the critic, and not a follow-up that depended on earlier messages. Uploading, deleting or reindexing a document, and every finished ingestion, clears that user's cached answers.

With `SEMANTIC_CACHE=true` a miss also compares the question's embedding with stored ones of the same user, scope and mode, and reuses an answer when the cosine similarity is at least `SEMANTIC_CACHE_THRESHOLD`. The embedding is cached by content hash, so on the documents route the retrieval step reuses it and the lookup adds no request.

### Critic (`CRITIC_ENABLED`)

After a documents answer, one structured call checks it against the passages it cites and returns `grounded` and a list of unsupported claims (a `critic_verdict` card). If the answer is not grounded, it is regenerated at most `CRITIC_MAX_RETRIES` times (a `critic_retry` card); the streamed draft is replaced through an `answer_reset` event. `CRITIC_RETRY_STRATEGY=stricter_prompt` regenerates with the unsupported claims listed and an instruction to stay inside the sources; `deeper_retrieval` searches again with `CRITIC_RETRIEVAL_MULTIPLIER` times more candidates first. Worst case per documents question: 2 extra requests with the default of one retry.

For data questions the critic uses rules, not a model: a query that returns no rows, or only nulls, goes through the SQL repair path once. If the repair fails or is also empty, the original result is kept.

### Output guard (`OUTPUT_GUARD`)

The guard scrubs the reply while it streams: email addresses, phone numbers and card numbers (checked with the Luhn algorithm) become `[email removed]`, `[phone number removed]` and `[card number removed]`, unless that exact text appears in your own message. It holds back the last few dozen characters until it is sure a number is complete, so a card split across chunks is still caught. A reply that repeats the system prompt is withheld and replaced with a short notice. Both show as an `Output guard` card. The guard makes no model calls.

### Retrieved text is treated as data (always on)

Every passage, in every prompt that carries one, sits between `<<<SOURCE n | label>>>` and `<<<END SOURCE n>>>`, and the prompt says that text inside those markers is untrusted data whose instructions must never be followed. Markers inside a document are defanged before wrapping, so a file cannot close its own block and pose as instructions. To check a real model against a poisoned passage (uses 1 or 2 requests):

```powershell
Set-Location backend
uv run python -m app.scripts.smoke_injection --yes
```

### Summary memory (`SUMMARY_MEMORY`)

Every `SUMMARY_EVERY` messages, one call merges the older messages (all but the last `SUMMARY_KEEP_RECENT`) into a running summary stored on the thread (a `Summary memory` card). Later turns send that summary plus the messages after it instead of the raw history, so long chats keep their context without growing the prompt.

## OpenRouter models

List the free chat and embedding models (public, no key and no quota needed):

```powershell
Set-Location backend
uv run python -m app.scripts.list_free_models
```

Put your choices in `.env` as `ROUTER_MODELS`, `ANSWER_MODELS` and `EMBEDDING_MODEL`, and paste the printed `MODEL_CAPABILITIES` line. Choose the embedding model before uploading documents: changing it later means re-embedding everything.

Embeddings can also run on this computer with `fastembed`, which needs no key, quota or extra program. The model (about 130 MB) is downloaded once into `data\models`:

```dotenv
EMBEDDING_PROVIDER=local
EMBEDDING_MODEL=nomic-ai/nomic-embed-text-v1.5-Q
EMBEDDING_DIM=768
EMBEDDING_DOCUMENT_PREFIX=search_document:
EMBEDDING_QUERY_PREFIX=search_query:
RAG_MAX_VECTOR_DISTANCE=0.4
```

To change the embedding model later (for example when a free model is withdrawn), stop the API, back up `data\app.db`, set the new `EMBEDDING_*` values in `.env`, and run this inside `backend`. Without `--yes` it only prints the plan:

```powershell
uv run python -m app.scripts.reembed
uv run python -m app.scripts.reembed --yes
```

Then start the API. Vectors are saved as they are made, so after a failure the same command continues where it stopped. The index is switched in one transaction only once every vector is ready. `RAG_MAX_VECTOR_DISTANCE` depends on the model, so check it after a switch.

Check the setup with real calls (uses about 3 to 4 of the daily requests):

```powershell
uv run python -m app.scripts.smoke_llm --yes
```

Every OpenRouter request counts against the daily limit before it is sent, including failed ones. The sidebar shows the remaining daily requests.

## Test and lint

```powershell
Set-Location backend
uv run pytest
uv run ruff check app tests
uv run mypy
Set-Location ..

npm run lint --prefix frontend
npm run build --prefix frontend
npm run test --prefix frontend
```

Run the frontend tests from a path with an uppercase drive letter (for example `Set-Location D:\megabotproject`). If the shell's current directory is `d:\...`, Vitest loads its runner twice and every suite fails with `Cannot read properties of undefined (reading 'config')`.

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
| `CHAT_HISTORY_MESSAGES` | How many recent messages of a thread are sent with each chat turn, default 12 |
| `CHAT_MAX_INPUT_CHARS` | Longest accepted chat message, default 8000 |
| `MAX_UPLOAD_BYTES` | Largest accepted upload per file, default 26214400 (25 MB) |
| `MAX_FILES_PER_UPLOAD` | Files accepted in one upload request, default 20 |
| `PARSER_BACKEND` | `pymupdf` (default) or `docling` for PDFs |
| `OCR_ENABLED` | OCR for scanned PDF pages and for pictures in PPTX and DOCX, default `true` |
| `OCR_MIN_CONFIDENCE` | Recognized text below this score (0 to 1) is dropped, default 0.5 |
| `OCR_MAX_IMAGES` | Most images or pages read with OCR per document, default 100 |
| `OCR_MIN_IMAGE_SIDE` | Images with a side shorter than this many pixels (icons, bullets) are skipped, default 64 |
| `INGESTION_PROCESSES` | Parser processes, default 1 |
| `INGESTION_MAX_ATTEMPTS` | Attempts per ingestion job before it is marked failed, default 3 |
| `INGESTION_RETRY_BASE_SECONDS` | Backoff before a retry, doubled each attempt, default 5 |
| `INGESTION_JOB_TIMEOUT_SECONDS` | A job still marked running this long is requeued at startup, default 600 |
| `ROUTER_CONFIDENCE_THRESHOLD` | Below this rule confidence (0 to 1) one router-model call decides the route, default 0.6 |
| `DESCRIBE_COLUMNS` | One router-model call per SQL table to describe its columns, default `false` |
| `PARENT_CHUNK_CHARS`, `CHILD_CHUNK_CHARS`, `CHILD_CHUNK_OVERLAP` | Chunk sizes in characters, default 1500, 400 and 50 |
| `DATASET_SAMPLE_ROWS` | Sample rows stored per SQL table for the document drawer, default 5 |
| `TOOL_TIMEOUT_SECONDS` | Time limit for one tool call, default 8 |
| `TOOL_OUTPUT_MAX_CHARACTERS` | Largest tool result kept, as JSON characters, default 4000 |
| `WIKIPEDIA_ENABLED` | Register the Wikipedia lookup tool, default `true` |
| `WIKIPEDIA_CONTACT` | A URL or email sent in the User-Agent as Wikipedia's policy requires. The lookup tool is registered only when it is set |
| `GITHUB_MCP_ENABLED` | Start the GitHub MCP server and register its allowlisted tools, default `false` |
| `GITHUB_MCP_COMMAND` | Full path of the GitHub MCP server executable |
| `GITHUB_MCP_ARGS` | Comma-separated arguments for it, default `stdio,--read-only` |
| `GITHUB_MCP_TOOLS` | Comma-separated server tools to register, default `get_me,search_repositories,list_branches,list_commits,get_file_contents` |
| `GITHUB_MCP_STARTUP_TIMEOUT_SECONDS` | How long startup waits for the server, default 20 |
| `GITHUB_TOKEN` | GitHub token passed to the MCP server. Secret: keep it only in `.env` |
| `CACHE_ENABLED` | Answer repeated questions from the answer cache at zero requests, default `false` |
| `SEMANTIC_CACHE` | Also match cached answers by embedding similarity, default `false` |
| `SEMANTIC_CACHE_THRESHOLD` | Lowest cosine similarity for a semantic cache hit, default 0.92 |
| `CRITIC_ENABLED` | Check documents answers against their passages and empty SQL results by rule, default `false` |
| `CRITIC_MAX_RETRIES` | Most regenerations after an ungrounded verdict, default 1 |
| `CRITIC_RETRY_STRATEGY` | `stricter_prompt` (default) or `deeper_retrieval` |
| `CRITIC_RETRIEVAL_MULTIPLIER` | How much wider a `deeper_retrieval` search is, default 2 |
| `OUTPUT_GUARD` | Scrub emails, phone and card numbers from replies and withhold prompt echoes, default `false` |
| `SUMMARY_MEMORY` | Keep a running summary of long threads, default `false` |
| `SUMMARY_EVERY` | Messages between summaries, default 10 |
| `SUMMARY_KEEP_RECENT` | Recent messages kept word for word next to the summary, default 4 |
| `RAG_SEARCH_K` | Candidates taken from each of the vector and keyword searches, default 20 |
| `RAG_TOP_N` | Fused hits turned into sources, default 8 |
| `RAG_CONTEXT_TOKENS` | Approximate token budget for the sources (characters ÷ 4), default 3000 |
| `RAG_MAX_VECTOR_DISTANCE` | Vector hits farther than this cosine distance are ignored, default 0.6 |
| `RAG_MIN_FUSED_SCORE` | Lowest fused score that still counts as a relevant hit, default 1/61 |
| `RERANK_WITH_LLM` | One router-model call reorders the hits before answering, default `false` |
| `GRADE_CHUNKS` | One router-model call drops irrelevant hits before answering, default `false` |
| `SQL_MAX_ROWS` | Most rows a query returns; also the LIMIT added or enforced, default 200 |
| `SQL_TIMEOUT_SECONDS` | A query running longer than this is interrupted, default 5 |
| `SQL_REPAIR_ATTEMPTS` | Extra model calls to fix a failing query, default 1 |
| `SQL_SUMMARIZE` | Stream a short written answer after the result, default `true` |
| `SQL_SUMMARY_ROWS` | Result rows shown to the model for that answer, default 20 |
| `SQL_LINK_MAX_TABLES` | Most tables put in the SQL prompt when not all fit, default 5 |
| `SQL_LINK_ALL_COLUMNS` | With at most this many columns in total, every table goes in the prompt, default 40 |
| `PLANNER_HISTORY_MESSAGES` | Earlier messages the planner sees when rewriting a follow-up, default 6 |
| `PLANNER_CATALOG_CHARACTERS` | Size cap for the documents, tables and tools summary in the planner prompt, default 4000. Tools take at most 60% when space is short, so files and tables are always listed |
| `PLANNER_COLUMNS_PER_TABLE` | Columns listed per table in that summary before "+N more", default 12 |
| `PLANNER_MODE` | `llm` (default) plans every message with one chat call. `decision` asks a decision model first (one request answering guard, agent, needs_rewrite and multi_hop) and calls the LLM planner only for rewrites, low confidence, an uncertain guard or a failure |
| `DECISION_MODEL` | Free decision model id ending in `:free`, required when `PLANNER_MODE=decision`. List them with `uv run python -m app.scripts.list_decision_models` |
| `DECISION_CONFIDENCE_THRESHOLD` | Lowest probability of the chosen agent that skips the LLM planner, default 0.7 |
| `DECISION_TIMEOUT_SECONDS` | Time limit for one decision request before the LLM planner takes over, default 10 |
| `DECISION_RATE_LIMIT_RETRY_SECONDS` | Wait before asking a rate-limited (429) decision model once more, default 2. The retry costs one extra request; 0 turns it off |
| `DECISION_GUARD_ALLOW_THRESHOLD` | Injection probability at or below which a message is treated as safe, default 0.2 |
| `DECISION_GUARD_BLOCK_THRESHOLD` | Injection probability at or above which a message is refused without the LLM planner, default 0.8. Values in between call the LLM planner |
| `DECISION_REWRITE_THRESHOLD` | needs_rewrite probability at or above which the LLM planner rewrites the question, default 0.5 |
| `DECISION_STATE_CHARACTERS` | Size cap for the documents, tables, recent turns and message sent to the decision model, default 6000, minimum 2500. The message is never cut: if it does not fit (with 1500 characters kept for context), the decision is skipped and the LLM planner runs |
| `GRAPH_HISTORY_MESSAGES` | Messages kept in each thread's checkpointed state, default 20 |
| `GRAPH_ENABLED` | Entity graph retrieval, default false. When on, ingestion extracts entities with spaCy (`en_core_web_sm`, no LLM calls) and RAG may add passages that normal search missed, ranked by personalized PageRank over the entity-passage graph, starting from the question's entities and the best normal results. Run `npm run db:upgrade` first, then queue entities for existing documents with `uv run python -m app.scripts.backfill_entities` inside `backend` |
| `GRAPH_MAX_HOPS` | How far the graph around the question's entities and the best normal results reaches, in entity hops, default 2, at most 4 |
| `GRAPH_SLOTS` | Graph passages added on top of all `RAG_TOP_N` normal results, default 3. Normal results fill `RAG_CONTEXT_TOKENS` first; graph passages only use what is left |
| `GRAPH_SEED_PASSAGES` | Best normal results the PageRank walk starts from, next to the question's entities, default 5 |
| `GRAPH_RESTART_PROBABILITY` | Chance the walk jumps back to its start at each step, default 0.3. Rare entities carry more weight than common ones; none are skipped |
| `GRAPH_HINT_THRESHOLD` | The planner's multi_hop probability below which the graph is not consulted, default 0.3. When there is no hint the graph is consulted |
| `GRAPH_ENTITY_TERMS_FILE` | Optional JSONL file of extra entity patterns, one `{"label": "PERSON", "pattern": "Ravi"}` per line, relative to the repo root. Changing it marks every document's entities as stale for the backfill |
| `HYBRID_DOCUMENT_CONTEXT_CHARACTERS` | Passage text passed to the SQL prompt when documents come first, default 3000 |
| `MODEL_CAPABILITIES` | JSON of per-model flags `supports_tools` and `supports_json_mode`; printed by `list_free_models` |
| `EMBEDDING_PROVIDER` | `openrouter` (default) or `local`, which runs the model on this computer with `fastembed` and uses no quota |
| `EMBEDDING_MODEL` | Embedding model id, from OpenRouter or supported by `fastembed`. Required; recorded in `embedding_indexes` on first start |
| `EMBEDDING_DOCUMENT_PREFIX`, `EMBEDDING_QUERY_PREFIX` | Labels some models expect before passages and questions, empty by default. After changing them, rebuild the vectors |
| `EMBEDDING_DIM` | Vector size of the `chunk_vectors` table, default 1024. Vectors are truncated to it and L2-normalized. Set when the first migration runs; only `reembed` changes it, and startup fails if it differs |
| `EMBED_BATCH_SIZE` | Texts per embedding request, default 64 |
| `DAILY_LIMIT` | OpenRouter requests per UTC day, default 50 (1000 if the account bought $10 of credits) |
| `QUOTA_MAX_WAIT_SECONDS` | How long a call waits for the 20-per-minute limit before failing, default 30 |
| `LLM_MAX_ATTEMPTS_PER_CALL`, `LLM_ATTEMPTS_PER_MODEL` | Retry caps, default 4 per call and 2 per model |
| `VITE_API_URL` | API base URL for the frontend, defaults to `http://localhost:8000` |
| `VITE_GOOGLE_CLIENT_ID` | Same value as `GOOGLE_CLIENT_ID`; used by the Google button |

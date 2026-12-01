# CSE 412 backend and simulation assistant

This application builds on Justin's backend for the Chip Manufacturing Simulation Assistant. It uses the Phase 2 `cse412` PostgreSQL schema and sample data. A basic HTML, CSS and JavaScript interface is served by the same FastAPI application.

## What it does

- Provides six curated database operations: experiment configurations, file coverage, component capabilities, recorded queue summaries, completion identifier counts, and source issues.
- Accepts plain English questions at `/ask`. If a Gemini or OpenAI API key is provided, the model chooses one of the six operations. Gemini takes priority when both keys are set. It never writes or runs model-generated SQL. If no key is present or the model call fails, basic keyword routing is used.
- Returns database rows, the operation used, a short status message, and limitations. Answers are not free-form LLM narratives.
- Runs every query in a read-only transaction, with parameters, a ten-second timeout, and a 200-row limit. Configure a separately restricted PostgreSQL role as described below; the transaction setting alone is not a substitute for role permissions.

Unsupported requests return a message instead of invented results. Experiment comparisons, idle time, utilization, wait time, throughput calculations, exact result provenance searches, and charts are not implemented. The loaded sample covers only one experiment and some source files are partial. Queue means are per recorded row, not time-weighted. The folder-to-experiment mapping is provisional.

## 1. Database and a read-only role

For local WSL development, run `./start.sh` from the repository root. It creates the parent `.venv`, installs requirements when they change, starts a private PostgreSQL instance, loads `final_database_dump.sql` only when creating the database, and starts the application. It fills in a blank `DATABASE_URL` automatically and preserves existing keys. Open http://localhost:8000/ for the interface. The API documentation remains at http://localhost:8000/docs.

Enter a question and select Ask, or select one of the six example questions. Results show the returned database rows, description, message and limitations. The page handles loading, no matching records, unsupported questions, and connection errors. It uses the existing `/ask` endpoint and needs no Node installation or frontend build step. The three frontend files are in `static/`.

Local database storage and logs are in `../.postgres/`. Ctrl+C stops the backend; PostgreSQL stays running and is reused on the next start. Restarting does not reload existing data. A configured URL pointing elsewhere is used without starting or importing into that database. PostgreSQL server tools and Python 3.11+ with venv support must already be installed (`sudo apt install postgresql python3-venv` on Ubuntu if needed). The script does not run sudo. Only one startup per project runs at a time. The private local instance uses a Unix socket accessible only to your Linux user; it does not listen on TCP.

The manual database setup below is for connecting to an existing PostgreSQL installation. The local script handles these steps automatically for its own instance.

Load Rohan's existing Phase 2 database and sample first. For the temporary local server previously started on Rohan's Mac, port 55432 and socket directory `/tmp` were used. In Terminal, while connected as the database owner:

```bash
psql -h /tmp -p 55432 -d cse412_semiconductor
```

At the `psql` prompt run these commands once:

```sql
CREATE ROLE cse412_reader LOGIN;
GRANT CONNECT ON DATABASE cse412_semiconductor TO cse412_reader;
GRANT USAGE ON SCHEMA cse412 TO cse412_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA cse412 TO cse412_reader;
```

Enter `\q` to leave `psql`. The role has no password initially. The temporary server previously set up with local trust authentication accepts local users without a password and listens on a local socket only; use it only for local development. For other installations, configure authentication and set a password using the database administrator's normal method. Do not expose the trust-configured server to a network. If you create more tables later, grant SELECT on those tables explicitly too. Avoid giving the backend role write privileges or an administrator account.

For Rohan's temporary server, set this in `../.env` (the `cse412full` folder):

```text
DATABASE_URL=postgresql:///cse412_semiconductor?host=/tmp&port=55432&user=cse412_reader
```

For a standard server with password authentication, use `DATABASE_URL=postgresql://cse412_reader:YOUR_PASSWORD@localhost:5432/cse412_semiconductor` in the parent `.env`. Replace the placeholder password locally and URL encode special characters. Every teammate's PostgreSQL setup may differ.

## 2. Start the backend

From the repository root in WSL:

```bash
python3 -m venv ../.venv
../.venv/bin/python -m pip install -r requirements.txt
test -e ../.env || cp .env.example ../.env
```

Edit `../.env` for your own database connection. Optionally set `GEMINI_API_KEY` and `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), or Justin's existing `OPENAI_API_KEY` and `OPENAI_MODEL`. Configured questions are sent to the selected provider for operation selection; rows always come from PostgreSQL. Without a key, or if routing fails, keyword selection still runs the same real SQL queries. Keep credentials in the parent folder, outside GitHub. Existing shell variables take precedence; restart the server after changing settings.

Start the server:

```bash
../.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` to try the API. The server's health endpoint checks only that the web server is running, not that PostgreSQL or an LLM provider is reachable. Use an actual query to check the database connection.

## 3. Try it

For the frontend, send JSON with `Content-Type: application/json`:

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Show experiment cfg-3-2-1"}'
```

Other supported examples:

- `Show all source file coverage`
- `List component capabilities`
- `Show recorded queue values for cfg-3-2-1`
- `Show completion counts`
- `List data issues`

`GET /operations` lists supported operations. `POST /query/{operation}` accepts `{"experiment": "cfg-3-2-1"}` or `{}` and bypasses the natural-language router. Component capabilities are not filtered by experiment. Responses contain `operation`, `description`, `rows`, `row_count`, `message`, `limitations`, and `experiment_filter`; `/ask` additionally reports the routing mode. A decimal measurement is serialized as a string to avoid losing precision. Empty results can mean the database has no matching loaded records. Database errors return HTTP 503 without exposing credentials.

The default CORS origins are `http://localhost:3000` and `http://localhost:5173`; update `CORS_ORIGINS` in `../.env` if Vlad's development server uses a different origin. CORS is not authentication. This is a local class prototype without user authentication and should not be deployed publicly as-is.

## Verification

The checks in `test_api.py` exercise actual API behavior. Database checks query the configured PostgreSQL server and verify read-only transactions. Tests for services without configuration are explicitly skipped; they never substitute data or provider responses.

```bash
../.venv/bin/python -m unittest -v test_api
```

To include real Gemini routing requests (uses your Google project quota):

```bash
RUN_LLM_TESTS=1 ../.venv/bin/python -m unittest -v test_api
```

Before the presentation, run every operation against the team's database and verify the returned rows and limitations. The Phase 2 SQL in `CSE412_database_handoff/database/` remains the source for `queries.py`; the original real-data subset and its coverage documentation are retained. No alternate server or generated simulation results are provided.

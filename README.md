# CSE 412 backend and simulation assistant

This application builds on Justin's backend for the Chip Manufacturing Simulation Assistant. It uses the Phase 2 `cse412` PostgreSQL schema and the supplied Two-Stage simulation data. A basic HTML, CSS and JavaScript interface is served by the same FastAPI application.

## What it does

- Provides six curated database operations: experiment configurations, file coverage, component capabilities, recorded queue summaries, completion identifier counts, and source issues.
- Accepts plain English questions at `/ask`. If a Gemini or OpenAI API key is provided, the model chooses one of the six operations. Gemini takes priority when both keys are set. It never writes or runs model-generated SQL. If no key is present or the model call fails, basic keyword routing is used.
- Returns database rows, the operation used, a short status message, and limitations. With Gemini configured, a second model request explains the returned rows in a short Answer and optionally offers a clearly labeled Possible interpretation. Calculated measurements still come from SQL.
- Runs every query in a read-only transaction, with parameters, a ten-second timeout, and a 200-row limit. Configure a separately restricted PostgreSQL role as described below; the transaction setting alone is not a substitute for role permissions.

Unsupported requests return a message instead of invented results. Experiment comparisons, idle time, utilization, wait time, throughput calculations, exact result provenance searches, and charts are not implemented. The saved database contains all 18 supplied runs and all 451 available CSVs. Two expected component files are absent from their original runs and are recorded as data issues. Queue means are per recorded row, not time-weighted. The folder-to-experiment mapping is provisional.

## Start locally

From the repository root in WSL:

```bash
./start.sh
```

The script creates the parent `.venv`, installs requirements when they change, starts a private PostgreSQL instance, loads `final_database_dump.sql.gz` only when creating the database, and starts the application. It fills in a blank `DATABASE_URL` automatically and preserves existing keys. Open http://localhost:8000/ for the interface. The API documentation remains at http://localhost:8000/docs.

Choose All experiments or a configuration from the database, then enter a question and select Ask or select an example. Each configuration shows its recorded PA, PB and TW input quantities. An Answer appears below the compact example buttons, followed by the results table. Results show the experiment scope, database rows, description, message and limitations; a visible notice appears when the response reaches the 200-row limit. Component capabilities apply across experiments. The page handles loading, no matching records, unsupported questions, and connection errors. It uses the existing `/ask` endpoint and needs no Node installation or frontend build step. The three frontend files are in `static/`.

Local database storage and logs are in `../.postgres/`. Ctrl+C stops the backend; PostgreSQL stays running and is reused on the next start. Restarting does not reload existing data. A configured URL pointing elsewhere is used without starting or importing into that database. PostgreSQL server tools and Python 3.11+ with venv support must already be installed (`sudo apt install postgresql python3-venv` on Ubuntu if needed). The script does not run sudo. Only one startup per project runs at a time. The private local instance uses a Unix socket accessible only to your Linux user; it does not listen on TCP.

### Database files

- `final_database_dump.sql.gz` is the complete schema and data used for setup. `./start.sh` restores it automatically for a new local database.
- `database/schema.sql` is a readable reference for the 17-table structure and coverage/provenance views. It is not an additional setup step.
- `database/example_queries.sql` contains read-only SQL examples against the full dataset.
- `database/phase2_queries.sql` retains the team's INSERT, UPDATE, DELETE and SELECT demonstrations. It uses real existing metadata, requires a writable owner connection, and rolls back its changes.

There is one database setup: the full dump. Do not load `schema.sql` after the dump. The old sample loader and separate handoff instructions have been removed.

For a separate PostgreSQL installation, restore the full dump into an empty database, create a login with CONNECT, schema USAGE and table SELECT permissions, and put that login's connection URL in the parent `.env` as `DATABASE_URL`. For example: `postgresql://cse412_reader:YOUR_PASSWORD@localhost:5432/cse412_semiconductor`. Local `./start.sh` handles this automatically.

## Import the original data into an existing local database

New setups load the full saved database automatically through `./start.sh`. An older local database is preserved on restart; upgrade it by starting the app in one terminal, then running this once from the repository root in another terminal:

```bash
../.venv/bin/python import_data.py
```

The importer reads `../Project Raw Data/Two-Stage Dataset/` directly. Use `--source "/path/to/Project Raw Data"` for a different location. It extends the existing tables, keeps matching rows and IDs, rejects conflicts, and verifies every CSV's coverage. Repeating it adds no duplicates. Original CSVs stay in their current location. Importing extends the same database used by the application.

The local importer automatically uses the owner login on the private local socket, while the application keeps its read-only login. For an existing external server, set `IMPORT_DATABASE_URL` in the parent `.env` to a separately authorized writable connection. No writable credentials are sent to the browser.

To refresh the shared saved database after a successful import:

```bash
../.venv/bin/python import_data.py --export-dump
```

The full snapshot is compressed as `final_database_dump.sql.gz` for GitHub. It contains 18 configurations/runs, 451 CSVs, 321,077 source records, and 4,164,755 observation cells. Five log files are registered by original file identity, size and hash; their contents remain in the local source folder. Importing more data does not implement the deferred analysis metrics or experiment-comparison operations by itself. Existing query responses are limited to 200 rows; include an experiment code to narrow a large result.

## Configuration

`./start.sh` is the startup command. Local credentials and settings are in `../.env`, outside the repository. Optionally set `GEMINI_API_KEY` and `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), or Justin's existing `OPENAI_API_KEY` and `OPENAI_MODEL`. Questions are sent to the selected provider for operation selection; rows always come from PostgreSQL. Gemini additionally receives the question, selected operation, experiment scope, limitations and returned rows to explain them. Explanation input is bounded to 50,000 characters of row data; the page states when only a subset was explained. An explanation can include a tentative interpretation, which needs verification against the table and limitations. If Gemini is unavailable, the real table still appears with an answer-unavailable message. Unsupported questions and empty results do not trigger an explanation request. Without a key, or if routing fails, keyword selection runs the same real SQL queries. Existing shell variables take precedence; restart after changing settings.

The health endpoint checks the web server only. Use an actual question to check the database connection.

## Try the API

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

`POST /ask` accepts `{"question": "Show coverage", "experiment": "cfg-3-2-1"}`; the experiment is optional. A conflicting experiment in the question returns HTTP 400. The dropdown does not restrict shared component capabilities. `GET /operations` lists supported operations. `POST /query/{operation}` accepts `{"experiment": "cfg-3-2-1"}` or `{}` and bypasses the natural-language router. Component capabilities are not filtered by experiment. Responses contain `operation`, `description`, `rows`, `row_count`, `message`, `limitations`, and `experiment_filter`; `/ask` additionally reports `routing`, `answer`, `inference`, `answer_status` and `answer_rows`. Gemini explanations use an additional API request for supported questions with matching rows; OpenAI-only setups retain query routing without a generated explanation. A decimal measurement is serialized as a string to avoid losing precision. Empty results can mean the database has no matching loaded records. Database errors return HTTP 503 without exposing credentials.

The default CORS origins are `http://localhost:3000` and `http://localhost:5173`; update `CORS_ORIGINS` in `../.env` if Vlad's development server uses a different origin. CORS is not authentication. This is a local class prototype without user authentication and should not be deployed publicly as-is.

## Verification

The checks in `test_api.py` exercise actual API behavior. Database checks query the configured PostgreSQL server and verify read-only transactions. Tests for services without configuration are explicitly skipped; they never substitute data or provider responses.

```bash
../.venv/bin/python -m unittest -v test_api
```

To include real Gemini routing and answer requests (uses your Google project quota):

```bash
RUN_LLM_TESTS=1 ../.venv/bin/python -m unittest -v test_api
```

Before the presentation, run every operation against the team's database and verify the returned rows and limitations. `queries.py` contains the six application queries, adapted from the team's SQL examples in `database/`. All returned measurements come from the supplied source data.

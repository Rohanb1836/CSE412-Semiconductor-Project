# CSE 412 backend and simulation assistant

This is Justin's backend work for the Chip Manufacturing Simulation Assistant. It uses the Phase 2 `cse412` PostgreSQL schema and sample data. It is a FastAPI server for Vlad's interface, not a finished frontend.

## What it does

- Provides six curated database operations: experiment configurations, file coverage, component capabilities, recorded queue summaries, completion identifier counts, and source issues.
- Accepts plain English questions at `/ask`. If an OpenAI API key is provided, the model chooses one of the six operations. It never writes or runs model-generated SQL. If no key is present or the model call fails, basic keyword routing is used.
- Returns database rows, the operation used, a short status message, and limitations. Answers are not free-form LLM narratives.
- Runs every query in a read-only transaction, with parameters, a ten-second timeout, and a 200-row limit. Configure a separately restricted PostgreSQL role as described below; the transaction setting alone is not a substitute for role permissions.

Unsupported requests return a message instead of invented results. Experiment comparisons, idle time, utilization, wait time, throughput calculations, exact result provenance searches, and charts are not implemented. The loaded sample covers only one experiment and some source files are partial. Queue means are per recorded row, not time-weighted. The folder-to-experiment mapping is provisional.

## 1. Database and a read-only role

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

For Rohan's temporary server, set this in `backend/.env`:

```text
DATABASE_URL=postgresql:///cse412_semiconductor?host=/tmp&port=55432&user=cse412_reader
```

For a standard local server with password authentication, the example in `backend/.env.example` uses port 5432. Replace the placeholder password locally and URL encode special characters. Every teammate's PostgreSQL setup may differ.

## 2. Start the backend

In Terminal, go to the extracted package folder, then:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` for your own database connection. Optionally add an OpenAI API key and model name there. An API key is not included. When the key is configured, each submitted question is sent to OpenAI for routing and may incur API charges. Without a key, no question is sent to the LLM provider. Keep `.env` out of GitHub.

Start the server:

```bash
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000/docs` to try the API. The server's health endpoint checks only that the web server is running, not that PostgreSQL or OpenAI is reachable. Use an actual query to check the database connection.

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

The default CORS origins are `http://localhost:3000` and `http://localhost:5173`; update `CORS_ORIGINS` in `.env` if Vlad's development server uses a different origin. CORS is not authentication. This is a local class prototype without user authentication and should not be deployed publicly as-is.

## Verification

The included unit tests exercise endpoint behavior, unsupported requests, parameter forwarding, error handling, and rejection of unknown LLM-selected operations. They use a mocked database; they do not prove the SQL runs on your PostgreSQL installation or that an OpenAI account works.

```bash
pip install httpx
python -m unittest discover -s tests -v
```

Before the demo, run each operation against the actual database and verify the rows and limitations. Test the optional LLM route with your own API key, then test Vlad's interface together with the backend. The original Phase 2 SQL samples remain the source for the queries in `backend/queries.py`.

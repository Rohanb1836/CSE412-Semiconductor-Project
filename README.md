# Chip Manufacturing Simulation Assistant

CSE 412 student project using FastAPI, PostgreSQL, and basic HTML/CSS/JavaScript. Gemini or OpenAI answers general questions and writes read-only SQL for questions about the simulation data.

## Run

Requires Python 3.11+ with venv support and PostgreSQL 16+ server tools.

- Ubuntu/WSL: `sudo apt install postgresql python3-venv`.
- macOS with Homebrew: `brew install python@3.12 postgresql@16`. Postgres.app is also detected.

From the repository root in WSL/Linux or macOS:

```bash
./start.sh
```

Open http://localhost:8000/ (API docs: http://localhost:8000/docs). Choose an experiment, ask a question, or click an example. Ctrl+C stops the app; the local database stays running.

Startup creates `../.venv`, `../.env`, and `../.postgres`. It loads `final_database_dump.sql.gz` for a new database and preserves existing databases. No frontend build is needed.

The script finds Homebrew tools on Apple Silicon/Intel Macs, Postgres.app, and Linux PostgreSQL installations. For a custom PostgreSQL location use `CSE412_PG_BIN=/path/to/bin ./start.sh`. An existing local database requires its matching PostgreSQL major version; the script never upgrades or resets it.

Mac teammate check: start the app, confirm dashboard totals of 18 experiments / 28 components / 18 runs, then stop with Ctrl+C and run `./start.sh` again to confirm the saved database is reused. Use each machine's own local environment and database files.

## Settings

Put `GEMINI_API_KEY` or `OPENAI_API_KEY` in `../.env`; Gemini takes priority when both are set. Optional model names and connection settings are in `.env.example`. Restart after changes. Keep credentials outside GitHub.

Leave `DATABASE_URL` blank for automatic local setup. To use another PostgreSQL server, set it to a SELECT-only login; startup connects without importing. AI answers require a configured provider key.

## Data and API

The saved database contains 18 run folders and 451 CSVs. `database/` holds the schema reference and SQL examples; do not run `schema.sql` after restoring the dump. Run identities and some clock/unit conventions remain uncertain; interpretations need to respect those limitations.

`POST /ask` accepts `{"question": "How many observation cells are stored?", "experiment": null}`. Queries are read-only, have a ten-second timeout, and return at most 200 rows. The experiment selector is enforced by the backend. General explanations are labeled separately from database results.

All seven predefined operations remain available through `GET /operations` and `POST /query/{operation}`: `experiments`, `configuration_frequency`, `coverage`, `components`, `queue`, `completion`, and `issues`. Send `{}` or `{"experiment": "cfg-3-2-1"}`; component capabilities are shared and take no experiment filter.

## Tests and data updates

```bash
../.venv/bin/python -m unittest -v test_api
```

Prefix with `RUN_LLM_TESTS=1` to include real Gemini calls. Tests use actual services and skip unconfigured ones.

Only when updating the raw data, run `../.venv/bin/python import_data.py --export-dump`. It reads `../Project Raw Data/Two-Stage Dataset` (override with `--source`), preserves matching rows, and refreshes the shared dump. External imports require a writable `IMPORT_DATABASE_URL`.

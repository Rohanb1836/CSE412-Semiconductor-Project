# Chip Manufacturing Simulation Assistant

Two independent backends; run commands from the repository root.

## PostgreSQL backend
See [Justin’s instructions](JUSTIN_BACKEND_README.md).
Start: `../.venv/bin/python -m uvicorn main:app --reload --port 8001`

## UI demo backend
See [demo instructions](UI_DEMO_README.md).
Start: `../.venv/bin/python -m uvicorn backend.main:app --reload --port 8000`

# Chip Manufacturing Simulation Assistant

Python backend skeleton for Team 29's CSE 412 application. It provides a stable API so the UI can be built while Justin implements PostgreSQL and the LLM tools.

**Database status: demo fixtures only.** The default `mock` mode needs no key or internet. Optional `gemini_demo` mode uses your Gemini API key to explain those same fixtures. Queue chart values are synthetic. Other fixtures illustrate examples from the database handoff, but are not live query results. PostgreSQL is not connected; this skeleton does not complete the final project's database/LLM requirements.

## Start the backend in WSL

Use Python 3.11 or newer (tested on Python 3.12). Direct dependencies are pinned to the tested versions. In the repository root:

```bash
cd /home/leonv/projects/cse412full/CSE412-Semiconductor-Project
python3 -m pip install -r requirements.txt
python3 -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

A virtual environment is optional if your chosen interpreter already permits installing dependencies. If Ubuntu reports `externally-managed-environment`, use an existing environment or create a local environment; do not override system package protections. To keep local files outside Git, an optional environment belongs at the `cse412full` level:

```bash
python3 -m venv ../.venv
../.venv/bin/python -m pip install -r requirements.txt
../.venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

No activation is required when calling the environment's Python directly. Other teammates should use their own Python installation/environment.

Open **http://localhost:8000/docs** in your Windows browser to try the API. The OpenAPI contract is at `/openapi.json`. Stop the server with Ctrl+C.

No `.env` is needed for defaults. To customize settings, copy `.env.example` to `../.env` only if that file does not already exist, then edit the parent file at the `cse412full` level. This parent `.env` is loaded automatically. Restart after changing it; `.env` changes are not automatically reloaded by Uvicorn. Existing shell environment variables take precedence over `.env` values. `BACKEND_MODE=live` remains unimplemented and fails at startup.

Keep shared code, requirements, templates and documentation in `CSE412-Semiconductor-Project/`. Keep local secrets, environments and private notes in its parent `cse412full/` folder. Commits and pushes are handled manually by the team.

## Temporary Gemini setup

Edit `../.env` (outside the repository) and replace the key placeholder:

```dotenv
BACKEND_MODE=gemini_demo
GEMINI_API_KEY=PASTE_YOUR_GEMINI_API_KEY_HERE
GEMINI_MODEL=gemini-3.5-flash-lite
```

Use your own key from [Google AI Studio](https://aistudio.google.com/apikey). The default model is the same model used in the earlier Gemini experiment and is listed in [Google's model documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite). You can change `GEMINI_MODEL` to a model available to your key.

Install the updated requirements, then run the manual connection check from the repository root:

```bash
python3 -m pip install -r requirements.txt
python3 -m backend.check_gemini
```

Use your chosen Python interpreter consistently; for the optional parent environment, substitute `../.venv/bin/python` for `python3`. The check makes one real API request containing only a fixed connection-test prompt. It prints the reply or an actionable error; it never prints your key. There is no need to `source .env`.

Restart the server, open `/docs`, and try `/api/chat` with `{"question":"Show recorded diffusion queue values"}`. Each supported chat or named-query request in `gemini_demo` mode makes one Gemini request containing the question and selected demo response. It does not upload the repository, PDF, SQL dump, local configuration or credentials. Gemini rewrites only the answer text; the backend retains control of tables, charts, source references and result status. Mock keyword routing still selects the query; unrestricted natural-language tool selection is future work.

Unavailable/unsupported questions keep their local response and do not call Gemini. `/api/health` and list endpoints do not call Gemini either. `llm_connected` starts false and reflects the last attempted generation in that server process, not a continuous connectivity probe. The database flag stays false. Missing keys return HTTP 503 with instructions; provider errors use the same JSON error envelope as the rest of the API. Requests have a 20-second timeout and no automatic retries.

To turn Gemini off, set `BACKEND_MODE=mock` in the parent `.env` and restart. API use follows the quota/billing settings on your Google project. This setup has automated tests with a fake provider; actual key access is verified only when you run the manual check.

## API for the UI

Base URL: `http://localhost:8000/api`. JSON request and response bodies.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Server status, mode, database and LLM connection flags |
| GET | `/experiments` | Populate the experiment selector |
| GET | `/examples` | Populate example question buttons; some show unavailable-data states |
| GET | `/queries` | List supported named queries |
| GET | `/queries/{query_id}?experiment_id=cfg-3-2-1` | Get a table/chart result directly |
| POST | `/chat` | Submit a question and optional explicit query selection |

Example request:

```json
{
  "question": "Show the recorded diffusion queue values.",
  "experiment_id": "cfg-3-2-1",
  "query_id": "queues"
}
```

`question` is required and must contain 1–2000 characters. `experiment_id` defaults to `cfg-3-2-1`. `query_id` is optional: when provided, it explicitly selects the named query regardless of question wording. Example buttons can send the `query_id` returned by `/examples`; free text can omit it. Mock routing recognizes a few keywords only. Each request stands alone; conversational history is not implemented.

Every successful chat/query HTTP response contains:

| Field | Meaning |
| --- | --- |
| `request_id` | Unique identifier for the response |
| `mode` | `mock`, `gemini_demo` (real LLM over demo data), or reserved `live` |
| `status` | `ok`, `insufficient_data`, or `unsupported` |
| `question`, `experiment_id`, `query_id` | Request context; query ID can be null |
| `answer` | Plain text for the assistant message |
| `tables` | Tables with `title`, ordered `columns`, and `rows` |
| `charts` | Optional chart descriptions and data |
| `sources` | Source references; current entries have `is_demo: true` |
| `warnings` | Display alongside the answer, including demo and coverage notices |

Each table column has `key`, `label`, and `type` (`string`, `number`, `boolean`). Row objects use column keys. Chart objects have `type` (`line` or `bar`), `title`, `x_key`, `y_keys`, `x_label`, `y_label`, and `data`. The queue example supplies a line chart. Empty tables/charts/sources are empty arrays, never null. Do not assume a chart exists for every answer.

Unsupported questions and insufficient data are valid HTTP 200 responses; render their `answer` and `warnings` rather than a misleading empty chart. A missing experiment/query returns HTTP 404, and invalid input returns HTTP 422. These errors use:

```json
{"error": {"code": "experiment_not_found", "message": "That experiment is not available."}}
```

Gemini errors use this same envelope with HTTP 429 (quota/rate limit), 502 (provider failure/empty answer), 503 (missing key/SDK, rejected credentials or unavailable model), or 504 (timeout).

Fetch example:

```javascript
const response = await fetch("http://localhost:8000/api/chat", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    question: "Show the recorded diffusion queue values.",
    experiment_id: "cfg-3-2-1"
  })
});
const result = await response.json();
if (!response.ok) throw new Error(result.error?.message ?? "Request failed");
// Render result.answer, warnings, tables and optional charts.
```

Local frontend origins on ports 5173 and 3000 are enabled for both `localhost` and `127.0.0.1`. Add a different exact origin to `FRONTEND_ORIGINS` if needed. Serve the UI through a local dev server; opening an HTML file directly produces a different origin. Keep Gemini and database credentials in the backend, never in frontend code. This server is intended for local development and has no user authentication.

## Integration handoff for Justin

- `backend/models.py` defines the shared response contract.
- `backend/main.py` owns HTTP routes, input validation and CORS.
- `backend/service.py` defines `AssistantService`; `MockAssistant` currently implements it.
- `backend/gemini.py` implements `GeminiDemoAssistant` for optional real text generation over fixtures.
- `backend/check_gemini.py` is the manual connection test.
- `backend/demo.py` contains the deterministic fixtures and example questions.
- `CSE412_database_handoff/` contains the existing schema, sample and queries; these files are unchanged.

Implement an `AssistantService` with `health()`, `experiments()` and `ask(request)` and inject it through `create_app(service=...)`. Preserve the models so the UI does not need to change. Update the default factory and configuration handling when enabling a real live mode. The example/query catalog is currently static; keep it synchronized with the capabilities of the live adapter.

The real implementation should:

1. Connect to the `cse412` schema using a dedicated PostgreSQL role with SELECT-only privileges. Parameterize inputs, set timeouts/row limits, and execute queries inside read-only transactions. Do not give an LLM a write-capable connection or unrestricted generated SQL.
2. Adapt the read-only SELECT examples in `database/example_queries.sql`. `phase2_queries.sql` also contains write demonstrations and must not be exposed wholesale as assistant tools.
3. Implement schema lookup and metadata search; let Gemini choose approved tools, retrieve database results, and explain those results. The Google SDK is included for temporary demo explanations; add the PostgreSQL driver when implementing the real data adapter.
4. Use `source_file_coverage` and `observation_provenance` to return coverage warnings and source evidence. Return finite JSON-compatible numeric values or preserve special source tokens as strings with explicit metadata.
5. Check data sufficiency and metric definitions before answering. Keep `Thruput` and `compute_Thru` distinct. Unknown or unavailable metrics should return an explicit status and explanation, not invented measurements.
6. Report actual connection state, use `mode: live`, and replace every demo source/fixture with real evidence. Keep errors free of credentials and connection strings.

The handoff documents **one configuration (`cfg-3-2-1`)**, a provisional run mapping, a complete factory transducer file, and three partial component files. It cannot yet establish cross-experiment comparisons, complete machine idle/utilization durations, time-weighted queue means, or causal bottlenecks. The mock demonstrates an `insufficient_data` state for those questions. Proposal examples using E101/E102 are not actual experiment IDs in this sample.

## Verification

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -q
```

Use the same interpreter for installation, tests and server startup. Tests cover the UI response contract, every example/named query, unverified metric responses, validation errors, unknown selections, request isolation, CORS, Gemini configuration, sanitized provider errors and preserving fixture tables/charts during real-generation mode. They require no PostgreSQL server and make no real Gemini requests.

Implementation references: [FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/), [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/), and [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/).

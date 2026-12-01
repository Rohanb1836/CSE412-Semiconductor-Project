"""CSE 412 simulation assistant API. Run with uvicorn main:app --reload."""
import json
import logging
import os
import re
import urllib.error
import urllib.request
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from queries import QUERIES

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
log = logging.getLogger(__name__)
app = FastAPI(title="Chip Manufacturing Simulation Assistant API", version="1.0.0")
origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/", response_class=FileResponse, include_in_schema=False)
def interface():
    return FileResponse(STATIC_DIR / "index.html")

class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

class QueryRequest(BaseModel):
    experiment: str | None = Field(default=None, max_length=100)

@contextmanager
def database():
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError("Install the backend requirements first.") from exc
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not configured.")
    with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as conn:
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout = '10s'")
            yield conn

def serializable(value):
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)

def run_query(name: str, experiment: str | None = None):
    query = QUERIES[name]
    with database() as conn:
        rows = conn.execute(query["sql"], {"experiment": experiment}).fetchall()
    # Round-trip converts Decimal and date values into JSON-safe strings.
    return json.loads(json.dumps(rows, default=serializable, allow_nan=False))

def choose_locally(question: str):
    text = question.lower()
    # Do not answer requests whose metric or intent is not implemented.
    if re.search(r'\b(compare|comparison|versus|\bvs\b|idle|utili[sz]ation|wait time|delay|throughput|trend|chart|plot|graph|highest|lowest|most|least|bottleneck)\b', text):
        return None
    if any(w in text for w in ("coverage", "loaded", "source file", "files", "provenance")):
        return "coverage"
    if any(w in text for w in ("warning", "issue", "anomal", "error")):
        return "issues"
    if any(w in text for w in ("queue", "congestion")):
        return "queue"
    if any(w in text for w in ("complet", "arrival", "arrived", "solved")):
        return "completion"
    if any(w in text for w in ("component", "machine", "step", "capabilit")):
        return "components"
    if any(w in text for w in ("experiment", "configuration", "product", "wafer")):
        return "experiments"
    return None

def select_query(question: str):
    """The LLM selects an allowlisted operation; it cannot submit SQL or fabricate an answer."""
    # These requests need work outside the supported tools, even if an LLM is enabled.
    if re.search(r'\b(compare|comparison|versus|vs|idle|utili[sz]ation|wait time|delay|throughput|trend|chart|plot|graph|highest|lowest|most|least|bottleneck)\b', question.lower()):
        return None, "unsupported"
    if re.search(r'\bE\d+\b', question, re.IGNORECASE):
        return None, "unsupported"
    tools = "\n".join(f"{key}: {v['description']}" for key, v in QUERIES.items())
    instruction = (
        "Choose the one database operation that completely answers the user's question. "
        "Return ONLY a JSON object with key operation, whose value must be one of the "
        "listed names or null if none fully answers it. Do not infer other operations.\n" + tools
    )
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key and gemini_key != "PASTE_YOUR_GEMINI_API_KEY_HERE":
        try:
            from google import genai
            from google.genai import types

            with genai.Client(
                api_key=gemini_key, vertexai=False,
                http_options=types.HttpOptions(
                    timeout=20000, retry_options=types.HttpRetryOptions(attempts=1),
                ),
            ) as client:
                response = client.models.generate_content(
                    model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                    contents=question,
                    config=types.GenerateContentConfig(
                        system_instruction=instruction, temperature=0,
                        max_output_tokens=512, response_mime_type="application/json",
                        response_schema={
                            "type": "OBJECT",
                            "properties": {"operation": {
                                "type": "STRING", "enum": list(QUERIES), "nullable": True,
                            }},
                            "required": ["operation"],
                        },
                    ),
                )
                operation = json.loads(response.text)["operation"]
            return (operation if isinstance(operation, str) and operation in QUERIES else None), "gemini"
        except Exception:
            log.warning("Gemini routing failed; using local routing")
            return choose_locally(question), "local_fallback"

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return choose_locally(question), "local"
    payload = {"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "temperature": 0,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": question},
        ], "response_format": {"type": "json_object"}}
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            obj = json.load(response)
        operation = json.loads(obj["choices"][0]["message"]["content"]).get("operation")
        return (operation if operation in QUERIES else None), "llm"
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        log.warning("LLM routing failed; using local routing")
        return choose_locally(question), "local_fallback"

def find_experiment(question: str):
    match = re.search(r'\bcfg-\d+-\d+-\d+\b', question, re.IGNORECASE)
    return match.group(0) if match else None

def package_result(name, experiment=None):
    if name not in QUERIES:
        raise HTTPException(404, "Unknown operation")
    try:
        data = run_query(name, experiment)
    except Exception as exc:
        log.error("Database query failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Database unavailable or query failed. Check DATABASE_URL and the PostgreSQL server.") from None
    return {"operation": name, "description": QUERIES[name]["description"],
            "experiment_filter": experiment, "rows": data, "row_count": len(data),
            "limitations": QUERIES[name]["limitations"] + " Results show only data loaded in this database.",
            "message": f"Found {len(data)} result(s)." if data else "No matching records were found in the loaded data."}

@app.get("/health")
def health():
    return {"status": "ok", "database_checked": False}

@app.get("/operations")
def operations():
    return {"operations": [{"name": k, "description": v["description"], "limitations": v["limitations"]} for k, v in QUERIES.items()]}

@app.post("/query/{operation}")
def query(operation: str, request: QueryRequest):
    if operation == "components" and request.experiment:
        raise HTTPException(400, "Component capabilities are not tied to a specific experiment in this data.")
    return package_result(operation, request.experiment)

@app.post("/ask")
def ask(request: Question):
    operation, mode = select_query(request.question)
    experiment = find_experiment(request.question)
    if not operation:
        return {"operation": None, "routing": mode, "rows": [], "row_count": 0,
                "message": "I can't answer that with the supported queries. Try asking about experiment configurations, source coverage, components, recorded queues, completion counts, or data issues.",
                "limitations": "Comparisons, idle time, utilization, wait time, and throughput calculations are not implemented."}
    if operation == "components" and experiment:
        return {"operation": None, "routing": mode, "rows": [], "row_count": 0,
                "message": "Component capabilities are not linked to an individual experiment in the loaded data.",
                "limitations": "Try asking about component capabilities without an experiment filter."}
    result = package_result(operation, experiment)
    result["routing"] = mode
    return result

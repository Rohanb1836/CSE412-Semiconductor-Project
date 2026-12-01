"""Run from the repository root: python -m uvicorn backend.main:app --reload."""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .demo import EXAMPLES, QUERIES
from .gemini import GeminiDemoAssistant, GeminiError
from .models import (
    AssistantResponse, ChatRequest, ErrorDetail, ErrorResponse, ExampleQuestion,
    Experiment, HealthResponse, QueryInfo,
)
from .service import AssistantService, MockAssistant, UnknownExperiment, UnknownQuery


def create_app(service: AssistantService | None = None) -> FastAPI:
    # Local settings live beside the repository, at the cse412full level.
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    mode = os.getenv("BACKEND_MODE", "mock").strip().lower()
    if service is None:
        if mode == "mock":
            service = MockAssistant()
        elif mode == "gemini_demo":
            service = GeminiDemoAssistant()
        else:
            raise RuntimeError("Use BACKEND_MODE=mock or gemini_demo. A live database adapter is not implemented.")

    app = FastAPI(
        title="Chip Manufacturing Simulation Assistant",
        version="0.1.0",
        description="UI skeleton with demo fixtures and optional Gemini explanations. PostgreSQL is not connected.",
        responses={status: {"model": ErrorResponse} for status in [404, 422, 429, 502, 503, 504]},
    )
    app.state.assistant = service
    origins = os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    def error(status: int, code: str, message: str) -> JSONResponse:
        body = ErrorResponse(error=ErrorDetail(code=code, message=message))
        return JSONResponse(status_code=status, content=body.model_dump())

    @app.exception_handler(GeminiError)
    def gemini_error(request: Request, exc: GeminiError) -> JSONResponse:
        return error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(UnknownExperiment)
    def unknown_experiment(request: Request, exc: UnknownExperiment) -> JSONResponse:
        return error(404, "experiment_not_found", "That experiment is not available.")

    @app.exception_handler(UnknownQuery)
    def unknown_query(request: Request, exc: UnknownQuery) -> JSONResponse:
        return error(404, "query_not_found", "Choose a query from GET /api/queries.")

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, "invalid_request", "Check required fields. Question must contain 1–2000 characters.")

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return app.state.assistant.health()

    @app.get("/api/experiments", response_model=list[Experiment])
    def experiments() -> list[Experiment]:
        return app.state.assistant.experiments()

    @app.get("/api/examples", response_model=list[ExampleQuestion])
    def examples() -> list[ExampleQuestion]:
        return EXAMPLES

    @app.get("/api/queries", response_model=list[QueryInfo])
    def queries() -> list[QueryInfo]:
        return QUERIES

    @app.get("/api/queries/{query_id}", response_model=AssistantResponse)
    def query_result(query_id: str, experiment_id: str = Query("cfg-3-2-1", min_length=1, max_length=100)) -> AssistantResponse:
        return app.state.assistant.ask(ChatRequest(
            question=f"Show {query_id}", experiment_id=experiment_id, query_id=query_id,
        ))

    @app.post("/api/chat", response_model=AssistantResponse)
    def chat(body: ChatRequest) -> AssistantResponse:
        return app.state.assistant.ask(body)

    return app


app = create_app()

"""The UI contract. Keep these response shapes when adding the real backend."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Cell = str | int | float | bool | None


class Experiment(BaseModel):
    id: str
    label: str
    description: str
    mapping_status: Literal["provisional", "verified"]


class ExampleQuestion(BaseModel):
    id: str
    question: str
    query_id: str | None = None


class QueryInfo(BaseModel):
    id: str
    title: str
    description: str


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    experiment_id: str = Field(default="cfg-3-2-1", min_length=1, max_length=100)
    # Optional explicit selection for UI example buttons; real LLM routing is deferred.
    query_id: str | None = None

    @field_validator("question")
    @classmethod
    def question_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()


class Column(BaseModel):
    key: str
    label: str
    type: Literal["string", "number", "boolean"] = "string"


class Table(BaseModel):
    title: str
    columns: list[Column]
    rows: list[dict[str, Cell]]


class Chart(BaseModel):
    type: Literal["line", "bar"]
    title: str
    x_key: str
    y_keys: list[str]
    x_label: str
    y_label: str
    data: list[dict[str, Cell]]


class Source(BaseModel):
    label: str
    reference: str
    is_demo: bool = True


class AssistantResponse(BaseModel):
    request_id: str
    mode: Literal["mock", "gemini_demo", "live"]
    status: Literal["ok", "insufficient_data", "unsupported"]
    question: str
    experiment_id: str
    answer: str
    query_id: str | None = None
    tables: list[Table] = Field(default_factory=list)
    charts: list[Chart] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    mode: Literal["mock", "gemini_demo", "live"]
    database_connected: bool
    llm_connected: bool


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail

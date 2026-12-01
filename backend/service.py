"""Replace MockAssistant with a live adapter without changing the HTTP API."""

import re
from typing import Protocol
from uuid import uuid4

from .demo import DEMO_WARNING, EXPERIMENTS, LIMIT_WARNING, QUERIES, result_for
from .models import AssistantResponse, ChatRequest, Experiment, HealthResponse


class UnknownExperiment(ValueError):
    pass


class UnknownQuery(ValueError):
    pass


class AssistantService(Protocol):
    """Justin's integration boundary; implementations must return the UI models."""

    def health(self) -> HealthResponse: ...

    def experiments(self) -> list[Experiment]: ...

    def ask(self, request: ChatRequest) -> AssistantResponse: ...


class MockAssistant:
    def health(self) -> HealthResponse:
        return HealthResponse(mode="mock", database_connected=False, llm_connected=False)

    def experiments(self) -> list[Experiment]:
        return [experiment.model_copy(deep=True) for experiment in EXPERIMENTS]

    def ask(self, request: ChatRequest) -> AssistantResponse:
        if request.experiment_id not in {experiment.id for experiment in EXPERIMENTS}:
            raise UnknownExperiment(request.experiment_id)
        if request.query_id is not None and request.query_id not in {query.id for query in QUERIES}:
            raise UnknownQuery(request.query_id)

        base = dict(request_id=str(uuid4()), mode="mock", question=request.question,
                    experiment_id=request.experiment_id, warnings=[DEMO_WARNING, LIMIT_WARNING])
        # Fixed routing makes UI work deterministic. This is not an LLM implementation.
        question = request.question.casefold()
        query_id = request.query_id
        if query_id is None:
            if re.search(r"\b(compare|comparison|idle|utilization|bottleneck|waiting|wait)\b", question):
                return AssistantResponse(
                    **base, status="insufficient_data",
                    answer=("This skeleton cannot establish that result. The handoff has only one "
                            "configuration and incomplete machine histories; the required metric "
                            "definitions and data must be verified first."),
                )
            # Do not silently answer about the default experiment if a different one is named.
            named_ids = re.findall(r"\b(?:e\d+|cfg-\d+-\d+-\d+)\b", question)
            if any(name != request.experiment_id.casefold() for name in named_ids):
                return AssistantResponse(
                    **base, status="unsupported",
                    answer="That experiment is not available in this demo. Select cfg-3-2-1.",
                )
            for candidate, terms in [
                ("coverage", ("coverage", "loaded", "complete", "partial")),
                ("provenance", ("provenance", "produced", "source file", "trace")),
                ("queues", ("queue", "diffusion")),
                ("throughput", ("throughput", "thruput", "rate")),
                ("configuration", ("configuration", "configured", "quantity", "quantities", "product")),
            ]:
                if any(term in question for term in terms):
                    query_id = candidate
                    break
        if query_id is None:
            return AssistantResponse(
                **base, status="unsupported",
                answer=("Try an example question about configuration, coverage, queues, reported "
                        "throughput or provenance. Free-form LLM interpretation is not connected yet."),
            )

        result = result_for(query_id)
        base["warnings"].extend(result.pop("warnings", []))
        return AssistantResponse(**base, status="ok", query_id=query_id, **result)

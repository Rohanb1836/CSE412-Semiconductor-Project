"""Deterministic UI fixtures, NOT database query results.

The experiment name and coverage counts mirror the handoff documentation.
Queue values below are synthetic and must never be used as simulation findings.
"""

from .models import Chart, Column, Experiment, ExampleQuestion, QueryInfo, Source, Table


EXPERIMENTS = [Experiment(
    id="cfg-3-2-1",
    label="Configuration PA=3, PB=2, TW=1",
    description="Demo of the handoff's single configuration; run mapping is provisional.",
    mapping_status="provisional",
)]

QUERIES = [
    QueryInfo(id="configuration", title="Experiment configuration",
              description="Configured product quantities."),
    QueryInfo(id="coverage", title="Data coverage",
              description="Loaded versus original records for each source file."),
    QueryInfo(id="queues", title="Recorded queue values",
              description="Queue observations in original source order; not a time-weighted average."),
    QueryInfo(id="throughput", title="Reported throughput fields",
              description="Separate reported fields with unresolved units and denominators."),
    QueryInfo(id="provenance", title="Result provenance",
              description="Trace a recorded value to its experiment, component and source file."),
]

EXAMPLES = [
    ExampleQuestion(id="configuration", question="What product quantities are configured?",
                    query_id="configuration"),
    ExampleQuestion(id="coverage", question="How much of each source file is loaded?",
                    query_id="coverage"),
    ExampleQuestion(id="queues", question="Show the recorded diffusion queue values.",
                    query_id="queues"),
    ExampleQuestion(id="throughput", question="Show the reported throughput fields.",
                    query_id="throughput"),
    ExampleQuestion(id="provenance", question="Which source file produced this result?",
                    query_id="provenance"),
    ExampleQuestion(id="comparison", question="Compare two experiments."),
    ExampleQuestion(id="utilization", question="Which machines have utilization above 90%?"),
]

DEMO_WARNING = "Demo response for UI development. No database query or Gemini request was made."
LIMIT_WARNING = (
    "The supplied handoff describes one configuration and partial component histories. "
    "Cross-experiment comparisons, idle durations, utilization and causal bottlenecks are not verified."
)


def column(key: str, label: str, numeric: bool = False) -> Column:
    return Column(key=key, label=label, type="number" if numeric else "string")


def result_for(query_id: str) -> dict:
    """Return new response objects so concurrent requests never share mutable results."""
    source = Source(label="Phase 2 database handoff (fixture reference)",
                    reference="CSE412_database_handoff/database/example_queries.sql")
    if query_id == "configuration":
        return dict(
            answer="The demo configuration has PA=3, PB=2 and TW=1 input wafers.",
            tables=[Table(title="Configured inputs", columns=[
                column("product_code", "Product"), column("input_quantity", "Input wafers", True)
            ], rows=[{"product_code": code, "input_quantity": quantity}
                     for code, quantity in [("PA", 3), ("PB", 2), ("TW", 1)]])],
            sources=[source],
        )
    if query_id == "coverage":
        return dict(
            answer="The demo shows one complete factory file and three partially loaded files.",
            tables=[Table(title="Source file coverage", columns=[
                column("file", "File"), column("loaded_records", "Loaded records", True),
                column("source_records", "Original records", True), column("load_state", "Coverage")
            ], rows=[{"file": filename, "loaded_records": loaded, "source_records": 241,
                      "load_state": "complete" if loaded == 241 else "partial"}
                     for filename, loaded in [("tr.csv", 241), ("a1.csv", 19),
                                              ("ab1.csv", 19), ("trd1.csv", 19)]])],
            sources=[source],
        )
    if query_id == "queues":
        rows = [{"source_row_number": n, "q_step1": q1, "q_step5": q5}
                for n, q1, q5 in [(2, 0, 0), (3, 1, 0), (4, 2, 0),
                                  (5, 1, 1), (6, 0, 1), (7, 0, 0)]]
        return dict(
            answer="These synthetic queue observations demonstrate the table and chart formats.",
            tables=[Table(title="Demo diffusion queues", columns=[
                column("source_row_number", "Source row", True),
                column("q_step1", "Step 1 queue", True), column("q_step5", "Step 5 queue", True)
            ], rows=rows)],
            charts=[Chart(type="line", title="Synthetic queue values", x_key="source_row_number",
                          y_keys=["q_step1", "q_step5"], x_label="Original source row",
                          y_label="Recorded queue count", data=rows)],
            sources=[source],
            warnings=["Queue fixture values are invented for UI layout. Source row is not elapsed time."],
        )
    if query_id == "throughput":
        return dict(
            answer=("The handoff preserves Thruput and compute_Thru separately. "
                    "Their units and denominators are unresolved; do not treat them as equivalent rates."),
            tables=[Table(title="Reported fields (handoff examples)", columns=[
                column("field", "Field"), column("reported_value", "Reported value", True),
                column("unit_status", "Unit status")
            ], rows=[{"field": "Thruput", "reported_value": 0.002411156968206236,
                      "unit_status": "unresolved"},
                     {"field": "compute_Thru", "reported_value": 0.00026316943725601997,
                      "unit_status": "unresolved"}])],
            sources=[source],
        )
    if query_id == "provenance":
        return dict(
            answer="This fixture demonstrates tracing a reported field to its original file and row.",
            tables=[Table(title="Example provenance", columns=[
                column("experiment_code", "Experiment"), column("source_folder", "Run folder"),
                column("component_code", "Component"), column("file", "Source file"),
                column("source_row_number", "Original row", True), column("variable_name", "Variable")
            ], rows=[{"experiment_code": "cfg-3-2-1", "source_folder": "3-2-1-241",
                      "component_code": "tr", "file": "tr.csv", "source_row_number": 238,
                      "variable_name": "Thruput"}])],
            sources=[source],
        )
    raise KeyError(query_id)

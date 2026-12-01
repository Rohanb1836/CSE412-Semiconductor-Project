"""Reference queries and validation/scoping for model-written PostgreSQL SELECTs."""

from pglast import ast, parse_sql
from pglast.stream import RawStream

DATA_TABLES = {
    "experiment", "product_type", "experiment_product", "simulation_run",
    "component_type", "factory_stage", "process_segment", "processing_step",
    "component", "component_step", "variable", "component_variable", "source_file",
    "source_column", "source_record", "observation", "import_issue",
    "source_file_coverage", "observation_provenance",
}
SCOPED_TABLES = {
    "experiment", "experiment_product", "simulation_run", "source_file", "source_column",
    "source_record", "observation", "import_issue", "source_file_coverage", "observation_provenance",
}
READ_FUNCTIONS = set("""count sum avg min max bool_and bool_or every array_agg string_agg
    json_agg jsonb_agg json_object_agg jsonb_object_agg json_build_object jsonb_build_object
    row_to_json to_json to_jsonb json_array_length jsonb_array_length json_array_elements
    jsonb_array_elements json_array_elements_text jsonb_array_elements_text
    round trunc ceil ceiling floor abs mod power sqrt sign exp ln log greatest least
    lower upper initcap btrim ltrim rtrim length char_length character_length octet_length
    substring substr split_part position strpos replace translate concat concat_ws left right
    regexp_matches regexp_match regexp_replace regexp_split_to_table regexp_split_to_array
    starts_with array_length cardinality array_position unnest generate_series
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
    percentile_cont percentile_disc mode stddev stddev_pop stddev_samp variance var_pop var_samp corr
    date_part date_trunc extract age to_char to_number to_date to_timestamp isfinite
""".split())
READ_TYPES = set("""text varchar bpchar name bool int2 int4 int8 smallint integer bigint
    float4 float8 real numeric decimal money date time timetz timestamp timestamptz interval
    json jsonb uuid bytea bit varbit oid record""".split())


def sql_nodes(value):
    """Walk PostgreSQL's parsed syntax, including nested queries and CTEs."""
    if isinstance(value, ast.Node):
        yield value
        for field in value:
            yield from sql_nodes(getattr(value, field))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from sql_nodes(item)


def prepare_select(sql_text, experiment=None):
    """Validate one SELECT and scope every run-dependent relation in its syntax tree."""
    if not isinstance(sql_text, str) or not sql_text.strip() or len(sql_text) > 20000:
        raise ValueError("Supply one SELECT of at most 20,000 characters.")
    try:
        statements = parse_sql(sql_text)
    except Exception:
        raise ValueError("The SQL could not be parsed as PostgreSQL.") from None
    if len(statements) != 1 or not isinstance(statements[0].stmt, ast.SelectStmt):
        raise ValueError("Only one SELECT query is allowed.")
    statement = statements[0].stmt
    nodes = list(sql_nodes(statement))
    ctes = {node.ctename for node in nodes if isinstance(node, ast.CommonTableExpr)}
    if ctes & DATA_TABLES:
        raise ValueError("CTE names must differ from the database table and view names.")
    used_tables = set()
    for node in nodes:
        kind = type(node).__name__
        if kind.endswith("Stmt") and not isinstance(node, ast.SelectStmt):
            raise ValueError("Every nested statement must also be a SELECT.")
        if isinstance(node, ast.SelectStmt) and (node.intoClause or node.lockingClause):
            raise ValueError("SELECT INTO and row locks are not allowed.")
        if isinstance(node, ast.WithClause) and node.recursive:
            raise ValueError("Use non-recursive SELECT queries.")
        if isinstance(node, ast.ParamRef):
            raise ValueError("Use SQL literal values; experiment scoping is applied by the server.")
        if isinstance(node, ast.RangeVar):
            if node.catalogname or node.schemaname not in (None, "cse412") or not node.inh:
                raise ValueError("Read only the supplied cse412 tables and views, without ONLY.")
            if node.relname in DATA_TABLES:
                used_tables.add(node.relname)
                node.schemaname = None
            elif node.schemaname or node.relname not in ctes:
                raise ValueError("The query references a table outside the supplied schema.")
        if isinstance(node, ast.ColumnRef) and len(node.fields) > 2:
            if len(node.fields) == 3 and isinstance(node.fields[0], ast.String) and node.fields[0].sval == "cse412":
                node.fields = node.fields[1:]
            else:
                raise ValueError("Use table aliases for column references.")
        if isinstance(node, ast.FuncCall):
            names = [part.sval for part in node.funcname]
            if len(names) > 2 or (len(names) == 2 and names[0] != "pg_catalog") or names[-1] not in READ_FUNCTIONS:
                raise ValueError("Use standard analytical, aggregate, window and text functions.")
            node.funcname = (ast.String(sval="pg_catalog"), ast.String(sval=names[-1]))
        if isinstance(node, ast.TypeName):
            names = [part.sval for part in node.names or ()]
            if not names or len(names) > 2 or (len(names) == 2 and names[0] != "pg_catalog") or names[-1] not in READ_TYPES:
                raise ValueError("Use built-in PostgreSQL scalar or array types.")
        if isinstance(node, ast.A_Expr) and node.name and len(node.name) > 1:
            raise ValueError("Schema-qualified custom operators are not allowed.")
        if kind in ("RangeTableFunc", "XmlExpr", "JsonTable"):
            raise ValueError("Read the supplied relations directly.")
    if not used_tables:
        raise ValueError("A data query must read at least one supplied table or view.")
    if experiment:
        # pglast quotes the selected value as a SQL string literal; never interpolate raw input.
        selected = RawStream()(ast.A_Const(val=ast.String(sval=experiment)))
        scope_sql = f"""WITH
          experiment AS (SELECT * FROM cse412.experiment WHERE lower(experiment_code)=lower({selected})),
          experiment_product AS (SELECT * FROM cse412.experiment_product WHERE experiment_id IN (SELECT experiment_id FROM experiment)),
          simulation_run AS (SELECT * FROM cse412.simulation_run WHERE experiment_id IN (SELECT experiment_id FROM experiment)),
          source_file AS (SELECT * FROM cse412.source_file WHERE run_id IN (SELECT run_id FROM simulation_run)),
          source_column AS (SELECT * FROM cse412.source_column WHERE source_file_id IN (SELECT source_file_id FROM source_file)),
          source_record AS (SELECT * FROM cse412.source_record WHERE source_file_id IN (SELECT source_file_id FROM source_file)),
          observation AS (SELECT * FROM cse412.observation WHERE source_file_id IN (SELECT source_file_id FROM source_file)),
          import_issue AS (SELECT * FROM cse412.import_issue WHERE run_id IN (SELECT run_id FROM simulation_run)),
          source_file_coverage AS (SELECT * FROM cse412.source_file_coverage WHERE run_id IN (SELECT run_id FROM simulation_run)),
          observation_provenance AS (SELECT * FROM cse412.observation_provenance WHERE experiment_id IN (SELECT experiment_id FROM experiment))
          SELECT 1"""
        scoped = parse_sql(scope_sql)[0].stmt.withClause
        if statement.withClause:
            scoped.ctes += statement.withClause.ctes
        statement.withClause = scoped
    return RawStream()(statement), bool(used_tables & SCOPED_TABLES)

QUERIES = {
    "configuration_frequency": {
        "description": "Count recorded run folders per experiment configuration, ordered by frequency, to show the most or least common configurations and any ties.",
        "limitations": "Frequency counts registered run folders, not files, observation rows, product rows or wafers. The folder-to-configuration mapping is provisional, and folders are not confirmed independent repetitions. Counts use only the selected experiment scope.",
        "sql": """SELECT e.experiment_code, count(r.run_id) AS recorded_runs
          FROM cse412.experiment e
          JOIN cse412.simulation_run r USING (experiment_id)
          WHERE (%(experiment)s::text IS NULL OR lower(e.experiment_code) = lower(%(experiment)s::text))
          GROUP BY e.experiment_code
          ORDER BY recorded_runs DESC, e.experiment_code LIMIT 200""",
    },
    "experiments": {
        "description": "List experiment configurations, products, quantities, and run folders.",
        "limitations": "The folder-to-experiment mapping is marked provisional in the source data.",
        "sql": """SELECT e.experiment_code, r.source_folder, r.mapping_status,
                 p.product_code, p.product_name, ep.input_quantity, ep.quantity_unit
          FROM cse412.simulation_run r
          JOIN cse412.experiment e USING (experiment_id)
          JOIN cse412.experiment_product ep USING (experiment_id)
          JOIN cse412.product_type p USING (product_type_id)
          WHERE (%(experiment)s::text IS NULL OR lower(e.experiment_code) = lower(%(experiment)s::text))
          ORDER BY e.experiment_code, r.source_folder, p.product_code LIMIT 200""",
    },
    "coverage": {
        "description": "Show loaded record coverage for registered source files.",
        "limitations": "Unregistered files are not necessarily missing from the original dataset.",
        "sql": """SELECT r.source_folder, c.component_code, v.relative_path, v.load_state,
                 v.loaded_records, v.source_record_count, v.loaded_observations,
                 v.full_source_observation_count, v.has_complete_coverage
          FROM cse412.source_file_coverage v
          JOIN cse412.simulation_run r USING (run_id)
          JOIN cse412.experiment e USING (experiment_id)
          JOIN cse412.component c USING (component_id)
          WHERE (%(experiment)s::text IS NULL OR lower(e.experiment_code) = lower(%(experiment)s::text))
          ORDER BY r.source_folder, c.component_code LIMIT 200""",
    },
    "components": {
        "description": "List documented component capabilities and associated process steps.",
        "limitations": "Component capabilities do not establish product-specific routes.",
        "sql": """SELECT c.component_code, ct.type_name, s.stage_number, ps.segment_name,
                 st.step_number, cs.role_description
          FROM cse412.component_step cs
          JOIN cse412.component c USING (component_id)
          JOIN cse412.component_type ct USING (component_type_id)
          JOIN cse412.factory_stage s USING (stage_id)
          JOIN cse412.processing_step st USING (step_id)
          JOIN cse412.process_segment ps ON ps.segment_id = st.segment_id
          ORDER BY c.component_code, st.step_number LIMIT 200""",
    },
    "queue": {
        "description": "Summarize recorded queue values by run and processing step.",
        "limitations": "Means use loaded records only and are not time-weighted; partial files cannot prove a factory-wide bottleneck.",
        "sql": """SELECT o.experiment_code, o.source_folder, o.component_code,
                 ps.segment_name, st.step_name, count(*) AS recorded_rows,
                 max(o.integer_value) AS max_queue,
                 round(avg(o.integer_value)::numeric, 2) AS mean_queue
          FROM cse412.observation_provenance o
          JOIN cse412.component c ON c.component_code = o.component_code
          JOIN cse412.component_type ct USING (component_type_id)
          JOIN cse412.processing_step st
            ON st.step_number = substring(o.variable_name FROM '^q_step([0-9]+)$')::smallint
          JOIN cse412.process_segment ps ON ps.segment_id = st.segment_id
          WHERE ct.type_name = 'Coordinator' AND o.variable_name ~ '^q_step[0-9]+$'
            AND (%(experiment)s::text IS NULL OR lower(o.experiment_code) = lower(%(experiment)s::text))
          GROUP BY o.experiment_code, o.source_folder, o.component_code,
                   ps.segment_name, st.step_number, st.step_name
          ORDER BY o.source_folder, max_queue DESC, st.step_number LIMIT 200""",
    },
    "completion": {
        "description": "Count observed arrival and completion identifiers by product, using complete source files.",
        "limitations": "Counts are source identifier counts in fully loaded factory files, not a general throughput rate.",
        "sql": """WITH tokens AS (
            SELECT o.run_id, o.experiment_id, o.variable_name AS stream,
                   m.token[1] AS identifier,
                   upper(substring(m.token[1] FROM '^[A-Za-z]+')) AS product_code
            FROM cse412.observation_provenance o
            JOIN cse412.source_file_coverage cov USING (source_file_id)
            CROSS JOIN LATERAL regexp_matches(o.raw_value, '\\{((?:Pa|Pb|TW|Tw)[0-9]+)\\}', 'g') AS m(token)
            WHERE o.component_code = 'tr' AND o.variable_name IN ('ariv', 'solved')
              AND cov.has_complete_coverage
          )
          SELECT e.experiment_code, r.source_folder, t.stream, t.product_code,
                 ep.input_quantity, count(DISTINCT t.identifier) AS distinct_identifiers
          FROM tokens t JOIN cse412.simulation_run r USING (run_id)
          JOIN cse412.experiment e ON e.experiment_id = t.experiment_id
          JOIN cse412.product_type p ON p.product_code = t.product_code
          JOIN cse412.experiment_product ep ON ep.experiment_id = t.experiment_id
                                              AND ep.product_type_id = p.product_type_id
          WHERE (%(experiment)s::text IS NULL OR lower(e.experiment_code) = lower(%(experiment)s::text))
          GROUP BY e.experiment_code, r.source_folder, t.stream, t.product_code, ep.input_quantity
          ORDER BY r.source_folder, t.stream, t.product_code LIMIT 200""",
    },
    "issues": {
        "description": "List recorded source data quality issues and their origin.",
        "limitations": "Issues describe registered source files and do not cover unregistered files.",
        "sql": """SELECT e.experiment_code, r.source_folder, f.relative_path,
                 i.source_row_number, i.issue_code, i.severity, i.disposition, i.detail
          FROM cse412.import_issue i
          JOIN cse412.simulation_run r USING (run_id)
          JOIN cse412.experiment e USING (experiment_id)
          LEFT JOIN cse412.source_file f USING (source_file_id)
          WHERE (%(experiment)s::text IS NULL OR lower(e.experiment_code) = lower(%(experiment)s::text))
          ORDER BY r.source_folder, f.relative_path, i.source_row_number LIMIT 200""",
    },
}

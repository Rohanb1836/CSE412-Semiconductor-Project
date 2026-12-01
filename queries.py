"""Curated, read-only queries adapted from the Phase 2 team's SQL."""

QUERIES = {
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

-- CSE 412 rev0. Read-only examples for sample_data.sql and later full imports.
-- Rows from different files are NEVER joined by timestamp or row position.
BEGIN READ ONLY;

-- 1. Authoritative configuration, with unknown execution identity explicit.
-- rev0: PA=3, PB=2, TW=1; mapping provisional; seed/repetition NULL.
SELECT r.source_collection, r.source_folder, r.mapping_status,
       r.seed, r.repetition_identifier, e.experiment_code,
       p.product_code, p.product_name, ep.input_quantity, ep.quantity_unit
FROM cse412.simulation_run r
JOIN cse412.experiment e USING (experiment_id)
JOIN cse412.experiment_product ep USING (experiment_id)
JOIN cse412.product_type p USING (product_type_id)
ORDER BY r.source_collection, r.source_folder, p.product_code;

-- 2. Loaded coverage versus the entire original files.
-- rev0: tr.csv 241/241 complete; a1/ab1/trd1 each 19/241 partial.
-- Unregistered files may simply be omitted from this sample, not absent in source.
SELECT r.source_folder, c.component_code, v.relative_path, v.load_state,
       v.loaded_records, v.source_record_count, v.loaded_full_width,
       v.loaded_untimed, v.loaded_timestamp_only, v.loaded_observations,
       v.full_source_observation_count, v.has_complete_coverage
FROM cse412.source_file_coverage v
JOIN cse412.simulation_run r USING (run_id)
JOIN cse412.component c USING (component_id)
ORDER BY r.source_folder, c.component_code;

-- 3. Relational component capabilities, without inventing product routes.
-- rev0: Machine A, Stage 1, supports Diffusion Steps 1 and 5.
SELECT c.component_code, ct.type_name, s.stage_number, ps.segment_name,
       st.step_number, cs.role_description, cs.evidence_ref
FROM cse412.component_step cs
JOIN cse412.component c USING (component_id)
JOIN cse412.component_type ct USING (component_type_id)
JOIN cse412.factory_stage s USING (stage_id)
JOIN cse412.processing_step st USING (step_id)
JOIN cse412.process_segment ps ON ps.segment_id = st.segment_id
ORDER BY c.component_code, st.step_number;

-- 4. Actual queue cells in original file order; this is not a time-weighted mean.
-- Blank, zero and nonzero values retain distinct raw/typed representations.
SELECT source_folder, component_code, source_row_number, outer_time, "tL",
       variable_name, raw_value, value_kind, integer_value
FROM cse412.observation_provenance
WHERE component_code = 'ab1' AND variable_name IN ('q_step1', 'q_step5')
ORDER BY source_folder, source_row_number, column_number;

-- 5. Factory reported output and state rate side by side at the output record.
-- No shared denominator/unit or authoritative rate is assumed.
-- rev0 tr.csv data row 238: Thruput 0.002411156968206236;
-- compute_Thru 0.00026316943725601997, clock about 22799.
SELECT rate.source_folder, rate.source_row_number, rate.outer_time, rate."tL",
       rate.raw_value AS "Thruput_raw", rate.numeric_value AS "Thruput",
       state.raw_value AS "compute_Thru_raw", state.numeric_value AS "compute_Thru",
       clock.raw_value AS clock_raw, clock.numeric_value AS clock,
       rate.relative_path, rate.line_start, rate.sha256
FROM cse412.observation_provenance rate
JOIN cse412.observation_provenance state
  ON state.record_id = rate.record_id AND state.variable_name = 'compute_Thru'
JOIN cse412.observation_provenance clock
  ON clock.record_id = rate.record_id AND clock.variable_name = 'clock'
WHERE rate.component_code = 'tr' AND rate.variable_name = 'Thruput'
  AND rate.value_kind = 'numeric_bag'
ORDER BY rate.source_folder, rate.source_row_number;

-- 6. Lexical product identifiers in complete factory files only.
-- This counts documented identifier strings, not rows or inferred lots.
-- rev0: arrivals and completions each PA=3, PB=2, TW=1; no repeated tokens.
WITH tokens AS (
    SELECT p.run_id, p.experiment_id, p.variable_name AS stream,
           m.token[1] AS identifier,
           upper(substring(m.token[1] FROM '^[A-Za-z]+')) AS product_code
    FROM cse412.observation_provenance p
    JOIN cse412.source_file_coverage coverage USING (source_file_id)
    CROSS JOIN LATERAL regexp_matches(p.raw_value, '\{((?:Pa|Pb|TW|Tw)[0-9]+)\}', 'g') AS m(token)
    WHERE p.component_code = 'tr' AND p.variable_name IN ('ariv', 'solved')
      AND coverage.has_complete_coverage
)
SELECT r.source_folder, t.stream, t.product_code, ep.input_quantity,
       count(*) AS token_occurrences, count(DISTINCT t.identifier) AS distinct_identifiers
FROM tokens t
JOIN cse412.simulation_run r USING (run_id)
JOIN cse412.product_type pt ON pt.product_code = t.product_code
JOIN cse412.experiment_product ep ON ep.experiment_id = t.experiment_id
                                AND ep.product_type_id = pt.product_type_id
GROUP BY r.source_folder, t.stream, t.product_code, ep.input_quantity
ORDER BY r.source_folder, t.stream, t.product_code;

-- 7. Latest fully exported record by ORIGINAL file order, only for complete files.
-- Final timestamp-only records have no fabricated counters/phase measurements.
WITH latest AS (
    SELECT DISTINCT ON (r.source_file_id) r.*
    FROM cse412.source_record r
    JOIN cse412.source_file_coverage f USING (source_file_id)
    WHERE f.has_complete_coverage AND r.row_kind IN ('timed_full', 'initial_untimed')
    ORDER BY r.source_file_id, r.source_row_number DESC
)
SELECT run.source_folder, c.component_code, r.source_row_number,
       r.outer_time, r."Phase", r."Sigma", r."tL", r."tN",
       v.variable_name, o.raw_value, o.integer_value
FROM latest r
JOIN cse412.source_file f USING (source_file_id)
JOIN cse412.component c USING (component_id)
JOIN cse412.simulation_run run USING (run_id)
JOIN cse412.observation o ON (o.record_id, o.source_file_id) = (r.record_id, r.source_file_id)
JOIN cse412.source_column sc ON (sc.source_file_id, sc.column_number) = (o.source_file_id, o.column_number)
JOIN cse412.variable v ON v.variable_id = sc.variable_id
WHERE c.component_code = 'tr' AND v.variable_name IN ('pa', 'pb', 'tw')
ORDER BY run.source_folder, v.variable_name;

-- 8. Retained structural anomalies are warnings, not discarded records.
-- rev0: one untimed initial and one timestamp-only final per file (8 issues).
SELECT r.source_folder, f.relative_path, i.source_row_number,
       i.issue_code, i.severity, i.disposition, i.detail
FROM cse412.import_issue i
JOIN cse412.simulation_run r USING (run_id)
LEFT JOIN cse412.source_file f USING (source_file_id)
ORDER BY r.source_folder, f.relative_path, i.source_row_number;

-- 9. Live counts: rev0 expectations; these grow legitimately after full import.
SELECT (SELECT count(*) FROM cse412.source_record) AS source_records,
       (SELECT count(*) FROM cse412.observation) AS observations,
       (SELECT count(*) FROM cse412.source_column) AS column_mappings,
       (SELECT count(*) FROM cse412.import_issue) AS issues;

-- 10. Relational integrity diagnostics: all five results must be zero.
SELECT 'record_without_file' AS check_name, count(*) AS violations
FROM cse412.source_record r LEFT JOIN cse412.source_file f USING (source_file_id)
WHERE f.source_file_id IS NULL
UNION ALL
SELECT 'observation_without_record', count(*)
FROM cse412.observation o LEFT JOIN cse412.source_record r
  ON (r.record_id, r.source_file_id) = (o.record_id, o.source_file_id)
WHERE r.record_id IS NULL
UNION ALL
SELECT 'observation_without_column', count(*)
FROM cse412.observation o LEFT JOIN cse412.source_column c
  ON (c.source_file_id, c.column_number, c.target_field) = (o.source_file_id, o.column_number, o.target_field)
WHERE c.column_number IS NULL
UNION ALL
SELECT 'column_without_logical_exposure', count(*)
FROM cse412.source_column c LEFT JOIN cse412.component_variable cv
  ON (cv.component_id, cv.variable_id) = (c.component_id, c.variable_id)
WHERE cv.variable_id IS NULL
UNION ALL
SELECT 'declared_complete_without_coverage', count(*)
FROM cse412.source_file_coverage WHERE load_state = 'complete' AND NOT has_complete_coverage;

COMMIT;

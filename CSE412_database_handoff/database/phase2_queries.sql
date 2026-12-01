-- CSE 412 Phase 2, Jackson: application queries (schema baseline rev0).
-- Run after schema.sql, data_part1.sql and data_part2.sql (or sample_data.sql).
-- Five demonstrations: INSERT, UPDATE, DELETE and two SELECTs. Each change is
-- followed by a SELECT that shows its effect.
-- The whole file runs in one transaction that ends in ROLLBACK, so the demo can
-- be repeated and the shared sample stays unchanged. Change the last line to
-- COMMIT to keep the changes.
\set ON_ERROR_STOP on
\pset pager off
BEGIN;

-- ---------------------------------------------------------------------------
-- Q1. INSERT: register a new experiment configuration and its simulation run.
-- The factory documentation (Table 4) lists configuration PA=0, PB=6, TW=0,
-- exported in supplied folder 0-6-0-235. One statement inserts the experiment,
-- its three configured quantities (zeros are legitimate) and the run, using the
-- generated experiment_id instead of a hard-coded key.
-- ---------------------------------------------------------------------------
WITH new_experiment AS (
    INSERT INTO cse412.experiment (experiment_code, description)
    VALUES ('cfg-0-6-0',
        'Assigned configuration code for documented input tuple Pa=0, Pb=6, Tw=0; not a simulator identifier.')
    RETURNING experiment_id
), new_quantities AS (
    INSERT INTO cse412.experiment_product (experiment_id, product_type_id,
        input_quantity, quantity_unit, evidence_ref)
    SELECT e.experiment_id, p.product_type_id, q.input_quantity, 'wafer',
           'Semiconductor Fabrication Factory.docx: Experiment Configurations/Table 4'
    FROM new_experiment e
    CROSS JOIN (VALUES ('PA', 0), ('PB', 6), ('TW', 0)) AS q(product_code, input_quantity)
    JOIN cse412.product_type p USING (product_code)
)
INSERT INTO cse412.simulation_run (experiment_id, source_collection, source_folder,
                                   mapping_status, encoded_count_token, description)
SELECT experiment_id, 'supplied-two-stage-dataset', '0-6-0-235', 'provisional', '235',
       'Registered before import; files not yet loaded.'
FROM new_experiment;

-- Effect: both configurations and their runs, quantities pivoted by product.
SELECT e.experiment_code, r.source_folder, r.mapping_status,
       max(ep.input_quantity) FILTER (WHERE p.product_code = 'PA') AS pa,
       max(ep.input_quantity) FILTER (WHERE p.product_code = 'PB') AS pb,
       max(ep.input_quantity) FILTER (WHERE p.product_code = 'TW') AS tw
FROM cse412.experiment e
JOIN cse412.simulation_run r USING (experiment_id)
JOIN cse412.experiment_product ep USING (experiment_id)
JOIN cse412.product_type p USING (product_type_id)
GROUP BY e.experiment_code, r.source_folder, r.mapping_status
ORDER BY e.experiment_code;

-- ---------------------------------------------------------------------------
-- Q2. UPDATE: triage data-quality warnings.
-- Every one of the 451 supplied CSVs begins with an untimed initial record, so
-- it is an expected export pattern rather than a defect. Downgrade those issues
-- from 'warning' to 'information' and record why. Other issue codes, such as
-- the timestamp-only final record whose meaning is unresolved, stay warnings.
-- ---------------------------------------------------------------------------
UPDATE cse412.import_issue
SET severity = 'information',
    detail = detail || ' Reviewed: present in all 451 supplied CSVs; expected export pattern.'
WHERE issue_code = 'INITIAL_UNTIMED'
  AND severity = 'warning';

-- Effect: issue counts by code and severity.
SELECT issue_code, severity, disposition, count(*) AS issues
FROM cse412.import_issue
GROUP BY issue_code, severity, disposition
ORDER BY issue_code, severity;

-- ---------------------------------------------------------------------------
-- Q3. DELETE: remove run registrations that never received any data.
-- A run can be registered ahead of import (Q1). If the folder is withdrawn
-- before loading, the empty placeholder is removed. The NOT EXISTS guards mean a
-- run with any loaded file or recorded issue can never be deleted here; the
-- foreign keys would reject that anyway, since no cascading deletes exist.
-- The experiment definition is kept, because configurations are reusable.
-- ---------------------------------------------------------------------------
DELETE FROM cse412.simulation_run r
WHERE NOT EXISTS (SELECT 1 FROM cse412.source_file f WHERE f.run_id = r.run_id)
  AND NOT EXISTS (SELECT 1 FROM cse412.import_issue i WHERE i.run_id = r.run_id)
RETURNING r.source_folder, r.mapping_status;

-- Effect: runs per experiment, with loaded file counts.
SELECT e.experiment_code, count(DISTINCT r.run_id) AS runs,
       count(f.source_file_id) AS loaded_files
FROM cse412.experiment e
LEFT JOIN cse412.simulation_run r USING (experiment_id)
LEFT JOIN cse412.source_file f USING (run_id)
GROUP BY e.experiment_code
ORDER BY e.experiment_code;

-- ---------------------------------------------------------------------------
-- Q4. SELECT: did the factory release and complete every configured wafer?
-- Proposal ties: throughput comparison between experiments (question 4) and
-- tracing a result back to its experiment and data file (question 7).
-- For each run and product, compare the configured input quantity with the
-- distinct wafer identifiers in the factory transducer's arrival (ariv) and
-- completion (solved) streams, plus when the last one of each product finished.
-- Only completely loaded factory files are used, so counts are not truncated.
-- Times are the recorded tL values in simulation time units.
-- ---------------------------------------------------------------------------
WITH tokens AS (
    SELECT o.run_id, o.experiment_id, o.variable_name AS stream, o."tL",
           m.token[1] AS wafer_id,
           upper(substring(m.token[1] FROM '^[A-Za-z]+')) AS product_code
    FROM cse412.observation_provenance o
    JOIN cse412.source_file_coverage cov USING (source_file_id)
    CROSS JOIN LATERAL regexp_matches(o.raw_value, '\{((?:Pa|Pb|TW|Tw)[0-9]+)\}',
        'g') AS m(token)
    WHERE o.component_code = 'tr'
      AND o.variable_name IN ('ariv', 'solved')
      AND cov.has_complete_coverage
)
SELECT r.source_folder, p.product_code, ep.input_quantity AS configured,
       count(DISTINCT t.wafer_id) FILTER (WHERE t.stream = 'ariv') AS arrived,
       count(DISTINCT t.wafer_id) FILTER (WHERE t.stream = 'solved') AS completed,
       round((100.0 * count(DISTINCT t.wafer_id) FILTER (WHERE t.stream = 'solved')
              / NULLIF(ep.input_quantity, 0))::numeric, 1) AS pct_completed,
       round(max(t."tL") FILTER (WHERE t.stream = 'solved')::numeric, 1) AS last_completion_tl
FROM cse412.simulation_run r
JOIN cse412.experiment_product ep USING (experiment_id)
JOIN cse412.product_type p USING (product_type_id)
LEFT JOIN tokens t ON t.run_id = r.run_id AND t.product_code = p.product_code
WHERE EXISTS (SELECT 1 FROM tokens x WHERE x.run_id = r.run_id)
GROUP BY r.source_folder, p.product_code, ep.input_quantity
ORDER BY r.source_folder, p.product_code;

-- ---------------------------------------------------------------------------
-- Q5. SELECT: where do wafers wait inside the Diffusion segment?
-- Proposal tie: "Which process segment had the highest average queue length?"
-- (question 2) and finding bottleneck candidates.
-- The Diffusion coordinator records one queue length per processing step
-- (q_step1, q_step5). The step number in each variable name is joined to the
-- processing_step and process_segment tables, so each queue is reported with
-- its documented step and segment. These are recorded values over the loaded
-- records only (a prefix and tail of ab1.csv in the sample), not a
-- time-weighted average, so they indicate candidate congestion points rather
-- than a proven bottleneck.
-- ---------------------------------------------------------------------------
SELECT o.source_folder, o.component_code AS coordinator, ps.segment_name, st.step_name,
       count(*) AS recorded_rows,
       count(*) FILTER (WHERE o.integer_value > 0) AS rows_with_queue,
       max(o.integer_value) AS max_queue,
       round(avg(o.integer_value)::numeric, 2) AS mean_queue
FROM cse412.observation_provenance o
JOIN cse412.component c ON c.component_code = o.component_code
JOIN cse412.component_type ct USING (component_type_id)
JOIN cse412.processing_step st
  ON st.step_number = substring(o.variable_name FROM '^q_step([0-9]+)$')::smallint
JOIN cse412.process_segment ps ON ps.segment_id = st.segment_id
WHERE ct.type_name = 'Coordinator'
  AND o.variable_name ~ '^q_step[0-9]+$'
GROUP BY o.source_folder, o.component_code, ps.segment_name, st.step_number,
         st.step_name
ORDER BY o.source_folder, max_queue DESC, st.step_number;

ROLLBACK;

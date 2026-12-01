# CSE 412 semiconductor database — rev1

**Package revision: rev1. Schema baseline: rev0.** Updated on 2026-10-22. The schema, sample and query SQL files are unchanged from the validated rev0 baseline; rev1 adds optional database creation and clearer loading instructions.

This handoff contains a PostgreSQL schema designed around the full supplied semiconductor simulation dataset, a small connected selection of real data, and read-only example queries. Full population and the complete importer are not included. No archive is created by this work; packaging and emailing are handled by the project owner. Distribution has not been recorded as completed.

## Files and loading order

| File | Purpose |
|---|---|
| `create_database.sql` | Optional first step for a new installation: creates cse412_semiconductor while connected to an existing maintenance database. Skip when it already exists. |
| `schema.sql` | Fresh-install DDL: 17 tables, keys, constraints, indexes, comments and two provenance/coverage views. No data INSERTs or local connection setup. |
| `sample_data.sql` | Explicit INSERTs for the real sample and its required parent/mapping rows, with conflict checks and safe identical-data reloading. |
| `example_queries.sql` | Ten read-only examples covering configuration, coverage, capabilities, queue cells, reported rates, identifiers, final counters, issues, counts and integrity. |
| `README.md` | Table meanings, load instructions, sample selection, limitations and revision/migration contract. |

Requires a running **PostgreSQL 16** server; the schema/sample/query files were validated on **16.15**. Other major versions have not been tested. Uses standard PostgreSQL types, identity columns, PL/pgSQL anonymous blocks and temporary tables; no third-party extension, Python package, source CSV, source directory, role provisioning or password setup is needed to load these files. The chosen database connection needs permission to create a schema/tables/views and temporary tables; the optional bootstrap also needs permission to create a database. Server setup and authentication are the teammate's local setup, not embedded in these files.

For a **new installation**, from the directory containing the five files, first connect to the existing maintenance database `postgres` and run:

```sh
psql -X -v ON_ERROR_STOP=1 -d postgres -f create_database.sql
```

`create_database.sql` contains `CREATE DATABASE cse412_semiconductor;`. Run it only if that database does not already exist. It is a separate step outside any transaction: do not use BEGIN/COMMIT or psql's `-1`/single-transaction option for it. If your chosen target database already exists, skip this step. An existing-database error is not a reason to drop or reset the database.

Then connect explicitly to the new project database and create its structure, load the sample, and run examples:

```sh
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f schema.sql
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f sample_data.sql
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f example_queries.sql
```

These commands use your normal PostgreSQL connection environment for the server/login. Add your own connection options if needed; no author's host, port, login, credentials or ownership assignments are embedded. `-d` selects the maintenance/project database explicitly; `-X` skips startup configuration, and `ON_ERROR_STOP=1` stops on SQL errors. Run each command only after the previous step succeeds. If using a different already-created target database, substitute its name for the three project `-d` arguments and skip create_database.sql.

A GUI SQL console can run create_database.sql against an existing maintenance database with transaction wrapping disabled, then reconnect to the project database before loading the other SQL files. `CREATE SCHEMA cse412` creates a namespace inside that project database; it does not create the database itself.

**Already loaded rev0?** Skip create_database.sql and schema.sql entirely. The table structure and sample/query files have not changed in rev1; no database upgrade or migration is needed. Do not rerun setup against the existing loaded project database. The sample's identical-data reload behavior described below remains available when deliberately reloading sample_data.sql.

`schema.sql` creates the logical namespace `cse412` inside the selected database and runs in a transaction. Use it on a fresh installation where that namespace does not exist. It deliberately fails on an existing namespace instead of resetting data or hiding schema drift. It contains no DROP/reset, database creation, ownership, role, credential or machine-path settings. **Do not rerun schema.sql as an upgrade script.**

`sample_data.sql` runs in one transaction. Temporary expected-data tables disappear at commit; they are not persistent application infrastructure. Literal measurements and metadata are inserted only after checking existing natural identities. Repeating the sample load retains identical rows and fails on conflicting content instead of overwriting it. If an error occurs, terminate/rollback the failed transaction before continuing. Do not disable constraints to force a load.

## What one row means

| Table | Grain and relationships |
|---|---|
| `experiment` | One reusable experiment/configuration definition, with a unique assigned code. |
| `product_type` | One documented category: PA/Product a, PB/Product b, TW/Test wafer; original Pa/Pb/Tw spellings retained. |
| `experiment_product` | One authoritative configured quantity per experiment/product pair, including legitimate zeros; quantity unit is documented as wafer. |
| `simulation_run` | One observed execution/export collection referencing an experiment. Multiple runs per experiment are allowed. Initial folder-to-run interpretation is provisional; seed/repetition remain unknown. |
| `component_type` | One component role, such as Machine, Coordinator or Transducer. |
| `factory_stage` | One documented factory stage. |
| `process_segment` | One process category, such as Diffusion; no single global order because segments recur. |
| `processing_step` | One generic numbered step linked to its process segment. |
| `component` | One reusable source component code, independent of its files in particular runs; optional stage/segment when unknown or factory-wide. |
| `component_step` | One documented component/step capability; this does not assert product-specific routing. |
| `variable` | One logical field name and its evidence/interpretation status. `outer_time` is an assigned alias for the unnamed first column. |
| `component_variable` | One logical variable exposed by one component, independent of physical column ordering. |
| `source_file` | One physical run artifact, identified by run and run-relative filename/path. Hash, bytes, header and source counts describe the **entire original file**, even for sampled files. |
| `source_column` | One original ordered CSV column, with raw spelling, component/variable relationship and destination field. |
| `source_record` | One original exported data record, including untimed initial and timestamp-only final records. A row is not automatically a discrete event. |
| `observation` | One noncommon source cell in a full-width record, retaining raw token and optional numeric/integer projection. Blank cells are included. |
| `import_issue` | One diagnosed source-quality issue at run/file/record/cell scope. Missing-file issues can reference a run/expected component without inventing a physical file. |

Primary/unique keys preserve source identity. Composite foreign keys bind a physical column to the file's component and a logical exposure, and bind each observation to its own record/file/column. File hashes are deliberately **not unique**: the full dataset includes different generator files with identical bytes. No cascading deletes are provided.

`source_file_coverage` compares loaded records/cells and mappings with full-source counts, checks each loaded row's cell count, and reports structural completeness. Declared `load_state` does not itself prove completeness. Source-row identities and mapping positions must also be correct; the importer must check raw/typed content independently.

`observation_provenance` joins a cell to its original header, ordinal, record/physical line, component, file hash, run and experiment. Configured quantities are joined separately through `experiment_product`, avoiding multiplication of cell rows by product categories.

Operational import batches, retry/job histories and application/deployment tables are deferred. They are not prerequisites for faithful source provenance. There are no wafer/lot/product-route tables or metric views based on unverified interpretation.

## Source representation and typing

The common fields are `outer_time`, `"Phase"`, `"Sigma"`, `"tL"`, and `"tN"` on `source_record`. The four quoted names retain original source capitalization. `raw_record` retains the original UTF-8 record text including its line ending; `raw_header_record` retains the header. All other cells are in `observation`, with original field names obtained through `source_column`/`variable`.

- `source_row_number` is one-based **after the header**, never renumbered by sampling. Physical lines in this sample are `source_row_number + 1`.
- `initial_untimed` retains the initial full-width row whose first token is one space. Its parsed outer time is NULL; it is not silently assigned time zero.
- `timestamp_only` retains the one-field last record. No missing phase/cell measurements are fabricated for it.
- Repeated timestamps and original within-file order are preserved. There is no timestamp primary key or assumed global same-row/microstep identity across files.
- Blank cell, finite zero, infinity, invalid token and absent column positions are distinct. `value_kind` classifies raw noncommon cells; integer fields use `integer_value`, floating/numeric-bag fields use `numeric_value`, and textual bags remain raw text.
- A scalar numeric bag such as `{ 0.002411156968206236} ` may have a parsed number while its braces/trailing spaces remain in `raw_value`. Arbitrary identifier or machine-signal bags are not treated as scalar measurements.
- PostgreSQL floating-point values preserve infinity. Promoted-field raw tokens are recoverable from the raw record and header mapping. Invalid common-field tokens would require a NULL typed projection plus a retained issue; the complete importer must enforce this contract.
- Hash algorithm is SHA-256 over original full-file bytes. Header signature is SHA-256 over UTF-8 compact JSON of the ordered original header array (`ensure_ascii=False`, separators comma/colon). Absolute source-root locations are not part of identity.

Dictionary descriptions, diagnostic issue text and assigned database codes are annotations, not extra simulated measurements. Logical unit/interpretation metadata is left NULL/unresolved or inferred where the source does not establish it.

## Exact real sample and coverage

The source is the supplied **Two-Stage Dataset**, folder **3-2-1-241**, documented configuration **PA=3, PB=2, TW=1**. `cfg-3-2-1` and `supplied-two-stage-dataset` are assigned configuration/import-namespace labels, not simulator-provided identifiers. The full original folder remains recorded. No seed or repetition number is invented.

| Original file | Included data record numbers | Loaded / original records | Noncommon observations | Coverage |
|---|---|---:|---:|---|
| `tr.csv` | 1–241 | 241 / 241 | 2,640 | Complete factory-transducer file |
| `a1.csv` | 1–16 and 239–241 | 19 / 241 | 198 | Machine A, Stage 1, prefix/tail only |
| `ab1.csv` | 1–16 and 239–241 | 19 / 241 | 126 | Diffusion coordinator prefix/tail only |
| `trd1.csv` | 1–16 and 239–241 | 19 / 241 | 414 | Diffusion transducer prefix/tail only |
| **Total** | Original numbering retained | **298 / 964** | **3,378** | 666 records intentionally omitted from these four files |

There are **72 column mappings**, **56 logical variables**, **72 component-variable exposures**, **294 full-width records** (290 timed plus four untimed), **four timestamp-only records**, and **eight retained structural warnings**. Full-file hashes/headers/counts are embedded in sample_data.sql and queryable in source_file.

Required metadata is included: three products and configured quantities, one configuration/run, four components and their roles, Stage 1/Diffusion, documented Steps 1 and 5 and Machine A capabilities, all needed variables/exposures/mappings. Empty/unrepresented parts of the full model are not padded with dummy records.

This sample was chosen to show connected real data, all three product categories, actual arrival/dispatch/queue signals, original order, zeros/blanks/infinity, unusual boundary records and both reported throughput fields. Complete factory identifier streams contain Pa0–Pa2, Pb0–Pb1 and TW0; arrivals and completions each contain 3/2/1 distinct product identifiers with no repeated identifier within either factory stream.

Only **1 of 18 runs, 4 of 451 CSVs, and 4 of 14 ordered layouts** are represented. It is not statistically representative. The other 21 CSVs in this run were omitted from the sample; they are not missing from the supplied source. Other stages/segments, generator files, logs, missing-file examples and experiment comparisons are not populated. The schema accommodates their established grains, but full-data ingestion has not yet been executed.

## Known analytical limits

Factory documentation describes state trajectories as piecewise constant and input/output trajectories as discrete events. Export rows mix state, sparse ports, counters and summaries; many components have unchanged values across successive rows.

The outer timestamp can precede recorded `tL`; same-time row positions across files are not assumed to be aligned events. The exact export convention, the meanings of the timing fields and all metric windows/units remain unresolved. Nominal machine-operation durations are documented in minutes, but this does not independently establish the units/denominators of every CSV field.

In this sample, factory record 238 reports:

| Original field | Raw numeric content |
|---|---|
| `Thruput` | `0.002411156968206236` (brace-wrapped output) |
| `compute_Thru` | `2.6316943725601997E-4` (state field) |
| `clock` | `22799.000000000004` |

Both reported rates are preserved separately. Source-level arithmetic across all 18 inspected factory files reproduced `Thruput` as completed identifier count / last solved-row tL, and final `compute_Thru` as completed identifier count / final clock. These are observed numerical relationships, **not verified general simulator formulas or a declaration that either rate is authoritative**. The two are not silently reconciled.

The examples therefore support provenance, configuration, recorded values, structural coverage and lexical identifier comparisons. They do not claim verified utilization, time-weighted average queues, per-step queue waiting or causal bottlenecks. Partial component histories are insufficient for duration integrals. A future metric must state its chosen clock, window, endpoints, state categories, missing-data behavior and interpretation status. Total elapsed/turnaround is not automatically queue waiting time. No Packaging segment or product-specific route is evidenced in this dataset.

## ER changes and full population contract

Compared with the Phase 1 ER model:

1. Add `simulation_run` between configuration and files, supporting multiple runs per experiment with unknown seed/repetition.
2. Keep configured quantities once in `experiment_product`; remove duplicate PA/PB/TW scalar columns from experiment. Recorded tr counters remain source evidence, not a second configuration store.
3. Move physical column positions from component-variable exposure to per-file `source_column` mappings, retaining an empty original time header.
4. Use source-record grain and row kinds, retaining all unusual records and timing fields without inventing an event sequence.
5. Make observation identity record/column-specific, and allow run-scoped quality issues for absent files.
6. Keep recurring process ordering in steps rather than one global segment order. Do not introduce unverified product routes/lots.
7. Keep sample/full structural coverage explicit; defer operational importer infrastructure.

The future full importer must use the same identities:

| Entity | Stable identity |
|---|---|
| Run | `(source_collection, source_folder)` |
| File | `(run_id, relative_path)`; path is relative to run, e.g. `a1.csv` |
| Source record | `(source_file_id, source_row_number)` |
| Source column | `(source_file_id, column_number)` |
| Observation | `(record_id, column_number)` |

Surrogate IDs are looked up, not reserved to particular sample ranges. Match metadata and full original file hashes/headers/counts, compare existing raw content and typed projections, and insert only missing records/cells. Existing-file metadata is **not** a reason to skip a partially sampled file. Equal hashes at different file identities do not justify merging them.

For these three partial files, the importer must add 222 missing records each, retain the existing sample records/cells and promote load_state only after full coverage/content checks. The complete tr file is verified and retained. Conflicting content at an existing identity must halt for review, not overwrite it. Sample loading after full population should still preserve identical sample records and keep genuinely complete file states.

Full-data target counts measured during read-only investigation: **451 CSVs, 321,077 source records, 4,164,755 noncommon observations, 8,157 file columns**, plus metadata. Five logs may be registered as provenance-only artifacts. These are expected counts, not claims that full population has happened. Atomic per-run loading, reconciliation, conflict handling, source comparisons and repeat-import checks belong to milestone 2. Importer code, full load, application, final team report and final INSERT/UPDATE/DELETE console demonstrations are not delivered here; the detailed Phase 2 rubric still requires the team to prepare those mutation demonstrations alongside SELECT queries.

## Validation actually performed

The unchanged rev0 schema/sample/query files were validated on PostgreSQL 16.15:

- Fresh DDL and real sample loading completed; all ten example queries executed successfully.
- Exact sample record/cell/mapping totals and partial/complete coverage reconciled.
- Every loaded raw record and promoted value, every noncommon raw/typed cell, every column mapping and all four original file hashes/headers/counts compared with source.
- Reloading sample_data.sql left all 17 persistent tables unchanged.
- A deliberately conflicting source record was rejected by the loader guard; rollback preserved the sample.
- Rolled-back negative tests confirmed quantity checks, configuration/product uniqueness, physical/logical component mapping, record/file observation consistency, numeric projection checks and exclusion of promoted fields from observations.
- Five orphan/coverage diagnostic queries returned zero violations; all 95 catalogued constraints were marked validated.
- All 451 source headers / 14 layouts were inspected against the common-field/ordinal contract without importing additional measurements. Full population, future migrations and other PostgreSQL major versions remain untested.

The rev1 bootstrap received static statement/safety and load-order checks only. It was not executed against the existing project database, and no new database was created for this documentation addition. The three baseline SQL files remain byte-identical to rev0.

## Revisions, migrations and sharing

| Revision | State | Changes |
|---|---|---|
| rev0 | Prepared/validated; owner handles packaging and distribution | Initial full-data schema, connected four-file real sample and read-only examples. |
| rev1 | Prepared; bootstrap statically checked; owner handles packaging and distribution | Add optional create_database.sql and explicit maintenance/project database loading steps. Table-schema baseline and the three original SQL files stay at rev0; no migration or database change. |

Keep filenames stable within each shared revision. After sharing rev0, retain its exact files/package and record their checksums. Later shared changes use rev1, rev2, etc.; note whether the schema baseline changes or only the documentation/sample/examples change. Do not silently replace an already shared revision.

Any table-schema change after handoff must include an explicit migration, for example `migrations/rev0_to_rev1.sql` for a future schema-baseline transition, with prerequisites, backfills, validation and upgrade instructions. Updated schema.sql is for fresh installations; existing teammates run the migration instead. Validate the previous baseline+sample upgrade and new fresh installation for equivalent structure/results. Package revisions and schema baselines are distinct: package rev1 still uses schema baseline rev0. This optional bootstrap/instruction addition requires no migration or changes to existing installations.

**Source attribution:** This data is provided by the Arizona Center for Integrative Modeling & Simulation for research and teaching purposes.

The supplied `DataPolicy.pdf`, sections 4–7, limits use to the authorized purpose and restricts distributing or making data available to third parties unless separately authorized in writing. Embedded sample INSERTs are source data even without attached CSV files. Confirm that intended team access/sharing is covered by the course/provider's authorization; attribution alone does not grant redistribution permission. The project owner handles recipient authorization, packaging and emailing. No public upload or distribution has been performed as part of this handoff preparation.

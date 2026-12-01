# CSE 412 database handoff

This package contains the team's Phase 2 PostgreSQL schema, original sample data and example queries for the Chip Manufacturing Simulation Assistant. It is a starting point for Justin's backend and can be copied into the project's GitHub repository.

## Contents

- `database/schema.sql`: 17-table schema, constraints and coverage/provenance views.
- `database/sample_data.sql`: the original connected sample and metadata.
- `database/example_queries.sql`: ten read-only examples.
- `database/phase2_queries.sql`: Phase 2 demonstrations, including write operations inside a transaction that rolls back.
- `database/phase2_README.md`: original detailed schema and sample documentation.
- `database/create_database.sql`: optional database creation command.

## Setup

The original package was validated with PostgreSQL 16.15. Install and start PostgreSQL 16, and connect using a local account that can create databases, schemas and tables. From the project folder:

```sh
psql -X -v ON_ERROR_STOP=1 -d postgres -f database/create_database.sql
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f database/schema.sql
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f database/sample_data.sql
psql -X -v ON_ERROR_STOP=1 -d cse412_semiconductor -f database/example_queries.sql
```

If the database already exists, skip the first command. Run the schema only in a fresh database without the `cse412` schema. The sample file is designed to tolerate an identical reload and to reject conflicting data. Never drop an existing database just to run this setup.

The schema is `cse412`, not `public`. Configure the backend with your own host, port, database name, username and password, for example through environment variables. Do not commit credentials or API keys.

## Handoff for Justin

- Use `cse412.observation_provenance` to trace results to a run, experiment, component, variable, source record and file.
- Use `cse412.source_file_coverage` to show how much of each file is loaded before interpreting observations.
- Start with `example_queries.sql` for configuration, metadata, observed values and provenance. The last two SELECT examples in `phase2_queries.sql` show wafer completion and recorded diffusion queue values.
- Use a PostgreSQL account with read-only permissions for the assistant. Parameterize user input and enforce read-only access at the database level. Do not execute unrestricted generated SQL with a write-capable account.
- The proposal includes experiment comparison and machine metrics, but these must not be presented as complete until the needed data and metric definitions have been verified.

## Data limits

The supplied sample represents one configuration, `cfg-3-2-1`, with a provisional mapping to the source folder. It includes the complete factory transducer file and partial records from three other files. This is not the entire dataset. The sample alone cannot establish a comparison between multiple experiments or complete factory-wide metrics. Queue averages in the Phase 2 demo are averages of loaded records, not time-weighted averages. Check the original README and coverage view before drawing conclusions.

## Database dump for submission

After loading and checking the final database, create a dump of the actual final state:

```sh
pg_dump --no-owner --no-privileges --format=plain -d cse412_semiconductor -f database/final_database_dump.sql
```

Test that dump by restoring it into a separate empty database before submitting it. Do not commit credentials or private data. The provided schema and sample scripts are seed files, not a dump of a running final database.

## Verification status

The source README reports prior testing on PostgreSQL 16.15. In this workspace, the database and queries could not be rerun because the local environment blocked PostgreSQL shared memory. The final database dump has not been generated. Run the setup and queries on a machine with a working PostgreSQL server before relying on the results.

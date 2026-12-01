-- CSE 412 package rev1: OPTIONAL fresh-database setup.
-- Connect to an existing maintenance database (such as postgres) first.
-- The connection must have permission to create a database.
-- Run only when cse412_semiconductor does not already exist.
-- Do not wrap this statement in BEGIN/COMMIT or a single-transaction runner.
-- After success, connect to cse412_semiconductor and load schema.sql,
-- sample_data.sql, then example_queries.sql. See README.md.
-- Existing installations skip this file; nothing is dropped or reset.
CREATE DATABASE cse412_semiconductor;

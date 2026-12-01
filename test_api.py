"""API/SQL checks and real PostgreSQL/Gemini tests; no mocked services.

Run python -m unittest -v test_api. Set RUN_LLM_TESTS=1 for real Gemini calls.
Unconfigured services are explicitly skipped.
"""
import os
import unittest
from fastapi.testclient import TestClient
import main
from queries import prepare_select


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_health_checks_only_the_server(self):
        self.assertEqual(self.client.get('/health').json(), {'status': 'ok', 'database_checked': False})

    def test_interface_and_assets_do_not_expose_credentials(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="question-form"', response.text)
        for asset in ['/static/app.js', '/static/styles.css']:
            self.assertEqual(self.client.get(asset).status_code, 200)
        self.assertEqual(self.client.get('/.env').status_code, 404)

    def test_reference_api_contracts_remain_available(self):
        operations = self.client.get('/operations').json()['operations']
        self.assertEqual({op['name'] for op in operations}, set(main.QUERIES))
        self.assertEqual(self.client.post('/query/unknown', json={}).status_code, 404)
        self.assertEqual(self.client.post('/query/components', json={'experiment': 'cfg-3-2-1'}).status_code, 400)

    def test_invalid_questions_are_rejected(self):
        for payload in [{}, {'question': ''}, {'question': 'x' * 2001},
                        {'question': 'Show coverage', 'experiment': 'x' * 101}]:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post('/ask', json=payload).status_code, 422)

    @unittest.skipIf(main.model_provider(), 'This check requires no configured AI provider.')
    def test_no_provider_returns_no_fake_answer(self):
        result = self.client.post('/ask', json={'question': 'What configurations are most common?'}).json()
        self.assertEqual(result['answer_status'], 'not_configured')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['rows'], [])


class SelectValidationTests(unittest.TestCase):
    def test_mutations_and_multiple_statements_are_rejected(self):
        for sql in [
            'DELETE FROM cse412.experiment', 'DROP TABLE cse412.experiment',
            'WITH gone AS (DELETE FROM cse412.experiment RETURNING *) SELECT * FROM gone',
            'SELECT * INTO TEMP saved FROM cse412.experiment',
            'SELECT * FROM cse412.experiment FOR UPDATE',
            'SELECT * FROM cse412.experiment; DELETE FROM cse412.experiment',
        ]:
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                prepare_select(sql)

    def test_outside_tables_and_administrative_functions_are_rejected(self):
        for sql in [
            'SELECT * FROM pg_catalog.pg_authid', 'SELECT * FROM public.experiment',
            "SELECT pg_read_file('/etc/passwd') FROM cse412.experiment",
            'SELECT pg_sleep(30) FROM cse412.experiment',
            "SELECT set_config('transaction_read_only','off',true) FROM cse412.experiment",
        ]:
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                prepare_select(sql)

    def test_experiment_scope_cannot_be_bypassed(self):
        for sql in ['SELECT * FROM ONLY cse412.experiment',
                    'WITH experiment AS (SELECT * FROM cse412.product_type) SELECT * FROM experiment']:
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                prepare_select(sql, 'cfg-3-2-1')

    def test_ctes_windows_and_literal_words_are_supported(self):
        sql, scoped = prepare_select("""WITH counts AS (
            SELECT e.experiment_code, count(*) AS runs FROM cse412.experiment e
            JOIN cse412.simulation_run r USING (experiment_id) GROUP BY e.experiment_code)
            SELECT *, dense_rank() OVER (ORDER BY runs DESC) AS frequency_rank FROM counts
            WHERE experiment_code NOT LIKE '%DELETE%'""", 'cfg-3-2-1')
        self.assertIn('dense_rank', sql)
        self.assertIn('%DELETE%', sql)
        self.assertTrue(scoped)


@unittest.skipUnless(os.getenv('DATABASE_URL'), 'DATABASE_URL is required for real PostgreSQL checks.')
class DatabaseTests(unittest.TestCase):
    def test_reference_operations_use_real_postgresql(self):
        with TestClient(main.app) as client:
            for operation in main.QUERIES:
                with self.subTest(operation=operation):
                    response = client.post(f'/query/{operation}', json={})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertLessEqual(response.json()['row_count'], 200)

    def test_transactions_are_read_only(self):
        with main.database() as connection:
            self.assertEqual(connection.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'], 'on')

    def test_full_aggregate_is_calculated_before_the_row_limit(self):
        result = main.run_generated_query('SELECT count(*) AS records FROM cse412.source_record')
        with main.database() as connection:
            actual = connection.execute('SELECT count(*) AS records FROM cse412.source_record').fetchone()['records']
        self.assertGreater(actual, 200)
        self.assertEqual(result['rows'], [{'records': actual}])

    def test_exact_limit_differs_from_truncation(self):
        result = main.run_generated_query('SELECT record_id FROM cse412.source_record ORDER BY record_id')
        self.assertEqual(result['row_count'], 200)
        self.assertTrue(result['truncated'])
        exact = main.run_generated_query('SELECT record_id FROM cse412.source_record ORDER BY record_id LIMIT 200')
        self.assertEqual(exact['row_count'], 200)
        self.assertFalse(exact['truncated'])

    def test_scope_applies_to_ctes_schema_names_subqueries_and_views(self):
        sql = """WITH files AS (SELECT source_file_id FROM cse412.source_file)
          SELECT DISTINCT cse412.experiment.experiment_code
          FROM cse412.experiment JOIN cse412.simulation_run USING (experiment_id)
          WHERE EXISTS (SELECT 1 FROM cse412.source_file f JOIN files USING (source_file_id)
                        WHERE f.run_id=simulation_run.run_id)"""
        result = main.run_generated_query(sql, 'cfg-3-2-1')
        self.assertEqual(result['rows'], [{'experiment_code': 'cfg-3-2-1'}])
        scoped = main.run_generated_query('SELECT DISTINCT experiment_code FROM cse412.observation_provenance', 'cfg-3-2-1')
        self.assertEqual(scoped['rows'], [{'experiment_code': 'cfg-3-2-1'}])

    def test_selection_is_quoted_and_metadata_is_shared(self):
        result = main.run_generated_query('SELECT experiment_code FROM cse412.experiment', "' OR 1=1 --")
        self.assertEqual(result['rows'], [])
        metadata = main.run_generated_query('SELECT component_code FROM cse412.component', 'cfg-3-2-1')
        self.assertTrue(metadata['rows'])
        self.assertIsNone(metadata['experiment_filter'])


@unittest.skipUnless(os.getenv('RUN_LLM_TESTS') == '1' and os.getenv('GEMINI_API_KEY'),
                     'Set RUN_LLM_TESTS=1 and GEMINI_API_KEY for real Gemini requests.')
class GeminiTests(unittest.TestCase):
    def test_general_question_needs_no_database_query(self):
        with TestClient(main.app) as client:
            response = client.post('/ask', json={'question': 'What is a manufacturing bottleneck?'})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['answer_kind'], 'general')
        self.assertEqual(result['answer_status'], 'generated')
        self.assertTrue(result['answer'])
        self.assertIsNone(result['operation'])
        self.assertEqual(result['rows'], [])

    @unittest.skipUnless(os.getenv('DATABASE_URL'), 'DATABASE_URL is required for real question-to-data checks.')
    def test_new_aggregate_question_uses_generated_sql(self):
        with TestClient(main.app) as client:
            response = client.post('/ask', json={'question': 'How many observation cells are stored in the database?'})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['operation'], 'sql', result)
        self.assertEqual(result['answer_status'], 'generated', result)
        with main.database() as connection:
            actual = connection.execute('SELECT count(*) AS total FROM cse412.observation').fetchone()['total']
        self.assertIn(actual, result['rows'][0].values())
        self.assertTrue(result['sql'])

    @unittest.skipUnless(os.getenv('DATABASE_URL'), 'DATABASE_URL is required for real question-to-data checks.')
    def test_common_configurations_question_uses_generated_sql(self):
        with TestClient(main.app) as client:
            response = client.post('/ask', json={'question': 'What are the most common experiment configurations?'})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['operation'], 'sql', result)
        self.assertEqual(result['answer_status'], 'generated', result)
        self.assertTrue(result['rows'])
        self.assertTrue(result['answer'].strip())


if __name__ == '__main__':
    unittest.main()

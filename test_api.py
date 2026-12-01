import os
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
import main

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_operations_exposes_only_curated_queries(self):
        response = self.client.get('/operations')
        self.assertEqual(response.status_code, 200)
        self.assertEqual({x['name'] for x in response.json()['operations']}, set(main.QUERIES))
        self.assertEqual(self.client.post('/query/unknown', json={}).status_code, 404)

    def test_question_uses_query_and_preserves_filter(self):
        with patch.object(main, 'run_query', return_value=[{'experiment_code': 'cfg-3-2-1'}]) as run:
            response = self.client.post('/ask', json={'question': 'Show experiment cfg-3-2-1'})
        self.assertEqual(response.status_code, 200)
        run.assert_called_once_with('experiments', 'cfg-3-2-1')
        self.assertEqual(response.json()['row_count'], 1)
        self.assertEqual(response.json()['routing'], 'local')

    def test_unsupported_requests_do_not_query_database(self):
        with patch.object(main, 'run_query') as run:
            for question in ('Compare two experiments', 'Which machine was idle the longest?', 'Show experiment E101'):
                response = self.client.post('/ask', json={'question': question})
                self.assertIsNone(response.json()['operation'])
            run.assert_not_called()

    def test_empty_results_and_database_error(self):
        with patch.object(main, 'run_query', return_value=[]):
            response = self.client.post('/query/coverage', json={})
            self.assertIn('No matching', response.json()['message'])
        with patch.object(main, 'run_query', side_effect=RuntimeError('secret password')):
            response = self.client.post('/query/coverage', json={})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('secret password', response.text)

    def test_component_filter_rejected(self):
        with patch.object(main, 'run_query') as run:
            response = self.client.post('/query/components', json={'experiment':'cfg-3-2-1'})
            self.assertEqual(response.status_code, 400)
            run.assert_not_called()

    def test_model_cannot_select_unknown_sql_or_operation(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, *args): return b'{"choices":[{"message":{"content":"{\\"operation\\":\\"DROP TABLE\\"}"}}]}'
        with patch.dict(os.environ, {'OPENAI_API_KEY':'test'}), patch('urllib.request.urlopen', return_value=FakeResponse()):
            operation, mode = main.select_query('Show experiment configurations')
        self.assertIsNone(operation)
        self.assertEqual(mode, 'llm')

if __name__ == '__main__':
    unittest.main()

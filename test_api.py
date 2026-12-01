"""API checks and real PostgreSQL/Gemini integration tests.

Run: python -m unittest -v test_api
Database checks require DATABASE_URL; live Gemini checks additionally require
RUN_LLM_TESTS=1 and GEMINI_API_KEY. Unconfigured services are reported as skipped.
"""

import os
import unittest

from fastapi.testclient import TestClient

import main


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_health_reports_only_server_status(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database_checked": False})

    def test_browser_interface_and_assets_are_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('id="question-form"', response.text)
        for asset in ["/static/app.js", "/static/styles.css"]:
            with self.subTest(asset=asset):
                self.assertEqual(self.client.get(asset).status_code, 200)
        self.assertEqual(self.client.get("/.env").status_code, 404)

    def test_operations_and_unknown_operation(self):
        response = self.client.get("/operations")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({operation["name"] for operation in response.json()["operations"]}, set(main.QUERIES))
        self.assertEqual(self.client.post("/query/unknown", json={}).status_code, 404)

    def test_unsupported_requests(self):
        for question in ["Compare two experiments", "Which machine was idle the longest?", "Show experiment E101"]:
            with self.subTest(question=question):
                response = self.client.post("/ask", json={"question": question})
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.json()["operation"])
                self.assertEqual(response.json()["rows"], [])
                self.assertEqual(response.json()["answer_status"], "unsupported")
                self.assertIsNone(response.json()["answer"])

    def test_component_filter_rejected(self):
        response = self.client.post("/query/components", json={"experiment": "cfg-3-2-1"})
        self.assertEqual(response.status_code, 400)

    def test_invalid_question_rejected(self):
        for payload in [{}, {"question": ""}, {"question": "x" * 2001},
                        {"question": "Show coverage", "experiment": "x" * 101}]:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/ask", json=payload).status_code, 422)

    def test_conflicting_experiment_selection_rejected(self):
        response = self.client.post("/ask", json={
            "question": "Show coverage for cfg-3-2-1", "experiment": "cfg-0-6-0",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("different experiment", response.json()["detail"])

    @unittest.skipIf(os.getenv("DATABASE_URL"), "This check is for a missing database connection.")
    def test_missing_database_returns_an_error(self):
        response = self.client.post("/query/experiments", json={})
        self.assertEqual(response.status_code, 503)
        self.assertIn("DATABASE_URL", response.json()["detail"])


@unittest.skipUnless(os.getenv("DATABASE_URL"), "DATABASE_URL is not configured; real database checks were not run.")
class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_curated_operations_against_postgresql(self):
        for operation in main.QUERIES:
            with self.subTest(operation=operation):
                response = self.client.post(f"/query/{operation}", json={})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["operation"], operation)
                self.assertIsInstance(result["rows"], list)
                self.assertEqual(result["row_count"], len(result["rows"]))
                self.assertLessEqual(result["row_count"], 200)

    def test_queries_use_real_read_only_transactions(self):
        with main.database() as connection:
            setting = connection.execute("SHOW transaction_read_only").fetchone()
            self.assertEqual(setting["transaction_read_only"], "on")

    def test_experiment_filter_is_a_bound_value(self):
        response = self.client.post("/query/experiments", json={"experiment": "' OR 1=1 --"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["rows"], [])


@unittest.skipUnless(
    os.getenv("RUN_LLM_TESTS") == "1" and os.getenv("GEMINI_API_KEY"),
    "Set RUN_LLM_TESTS=1 and GEMINI_API_KEY to make a real Gemini routing request.",
)
class GeminiTests(unittest.TestCase):
    def test_gemini_selects_an_existing_operation(self):
        operation, routing = main.select_query("Show experiment configurations")
        self.assertEqual(routing, "gemini")
        self.assertEqual(operation, "experiments")

    @unittest.skipUnless(os.getenv("DATABASE_URL"), "DATABASE_URL is required for the full question-to-database check.")
    def test_question_returns_postgresql_results(self):
        with TestClient(main.app) as client:
            response = client.post("/ask", json={
                "question": "Show completion counts", "experiment": "cfg-3-2-1",
            })
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["routing"], "gemini")
        self.assertEqual(result["operation"], "completion")
        self.assertEqual(result["experiment_filter"], "cfg-3-2-1")
        self.assertTrue(result["rows"])
        self.assertEqual(result["answer_status"], "generated", result)
        self.assertTrue(result["answer"].strip())
        self.assertEqual(result["answer_rows"], len(result["rows"]))
        self.assertTrue(result["inference"] is None or isinstance(result["inference"], str))


if __name__ == "__main__":
    unittest.main()

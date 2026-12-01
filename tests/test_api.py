import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.service import MockAssistant


@pytest.fixture
def client():
    with TestClient(create_app(MockAssistant())) as test_client:
        yield test_client


def test_health_distinguishes_running_server_from_live_integrations(client):
    assert client.get("/api/health").json() == {
        "status": "ok", "mode": "mock", "database_connected": False, "llm_connected": False,
    }


def test_all_example_questions_are_renderable_and_explicitly_demo(client):
    experiments = client.get("/api/experiments").json()
    for example in client.get("/api/examples").json():
        body = {"question": example["question"], "experiment_id": experiments[0]["id"]}
        if example["query_id"]:
            body["query_id"] = example["query_id"]
        response = client.post("/api/chat", json=body)
        assert response.status_code == 200
        data = response.json()
        assert data["mode"] == "mock"
        assert data["warnings"]
        assert data["answer"]
        assert all(key in data for key in ["request_id", "status", "tables", "charts", "sources"])
        for table in data["tables"]:
            assert all(set(row) == {column["key"] for column in table["columns"]} for row in table["rows"])
        for chart in data["charts"]:
            assert all(set([chart["x_key"], *chart["y_keys"]]) <= set(row) for row in chart["data"])


def test_named_queries_match_chat_contract(client):
    for query in client.get("/api/queries").json():
        result = client.get(f'/api/queries/{query["id"]}')
        assert result.status_code == 200
        assert result.json()["query_id"] == query["id"]


@pytest.mark.parametrize("question", ["Compare E101 and E102", "Which machines were idle longest?",
                                      "Show utilization above 90%", "Which machine is a bottleneck?"])
def test_unverified_metrics_never_produce_invented_findings(client, question):
    data = client.post("/api/chat", json={"question": question}).json()
    assert data["status"] == "insufficient_data"
    assert data["tables"] == data["charts"] == []


@pytest.mark.parametrize("body", [{}, {"question": "   "}, {"question": "x" * 2001},
                                  {"question": "queues", "sql": "DROP TABLE anything"}])
def test_invalid_requests_have_a_stable_error_shape(client, body):
    response = client.post("/api/chat", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_missing_selection_and_unsupported_question(client):
    assert client.post("/api/chat", json={"question": "queues", "experiment_id": "missing"}).status_code == 404
    assert client.get("/api/queries/missing").json()["error"]["code"] == "query_not_found"
    data = client.post("/api/chat", json={"question": "Tell me a joke"}).json()
    assert data["status"] == "unsupported"
    assert client.post("/api/chat", json={"question": "Show throughput for E101"}).json()["status"] == "unsupported"


def test_separate_requests_do_not_accumulate_mutable_warnings(client):
    payload = {"question": "queues"}
    first = client.post("/api/chat", json=payload).json()
    second = client.post("/api/chat", json=payload).json()
    assert first["request_id"] != second["request_id"]
    assert first["warnings"] == second["warnings"]


def test_frontend_preflight_and_origin_restrictions(client):
    headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "content-type"}
    response = client.options("/api/chat", headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == headers["Origin"]
    headers["Origin"] = "https://unconfigured.example"
    assert client.options("/api/chat", headers=headers).status_code == 400


def test_live_mode_cannot_silently_return_mock_results(monkeypatch):
    monkeypatch.setenv("BACKEND_MODE", "live")
    with pytest.raises(RuntimeError, match="live database adapter is not implemented"):
        create_app()

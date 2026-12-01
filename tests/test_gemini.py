from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google import genai

from backend.check_gemini import main as check_connection
from backend.gemini import (
    GeminiDemoAssistant, GeminiError, GeminiTextGenerator, KEY_PLACEHOLDER,
)
from backend.main import create_app
from backend.models import ChatRequest
from backend.service import MockAssistant


class FakeGenerator:
    def __init__(self):
        self.prompts = []

    def generate(self, prompt, system_instruction):
        self.prompts.append((prompt, system_instruction))
        return "This demo illustrates recorded queue values, not live database findings."


def test_gemini_changes_only_prose_and_reports_actual_request_state():
    generator = FakeGenerator()
    service = GeminiDemoAssistant(generator)
    request = ChatRequest(question="Show diffusion queues")
    assert not service.health().llm_connected
    result = service.ask(request)
    fixture = MockAssistant().ask(request)
    assert result.mode == "gemini_demo"
    assert service.health().llm_connected
    assert not service.health().database_connected
    assert result.tables == fixture.tables
    assert result.charts == fixture.charts
    assert result.sources == fixture.sources
    assert all(source.is_demo for source in result.sources)
    assert "No database query or Gemini request was made" not in " ".join(result.warnings)
    assert "synthetic" in generator.prompts[0][0].lower()


@pytest.mark.parametrize("question,status", [
    ("Compare E101 and E102", "insufficient_data"),
    ("Which machine has the highest utilization?", "insufficient_data"),
    ("Tell me a joke", "unsupported"),
])
def test_unavailable_questions_do_not_call_or_pay_for_gemini(question, status):
    generator = FakeGenerator()
    result = GeminiDemoAssistant(generator).ask(ChatRequest(question=question))
    assert result.mode == "gemini_demo"
    assert result.status == status
    assert generator.prompts == []
    assert "did not make a Gemini request" in result.warnings[0]


@pytest.mark.parametrize("key", ["", KEY_PLACEHOLDER])
def test_missing_key_is_actionable_and_server_still_starts(monkeypatch, key):
    monkeypatch.setenv("BACKEND_MODE", "gemini_demo")
    monkeypatch.setenv("GEMINI_API_KEY", key)
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/experiments").status_code == 200
        response = client.post("/api/chat", json={"question": "Show queues"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "gemini_key_missing"


def install_fake_sdk(monkeypatch, response=None, exception=None):
    recorded = {}

    def generate_content(**kwargs):
        recorded["request"] = kwargs
        if exception is not None:
            raise exception
        return SimpleNamespace(text=response)

    class FakeClient:
        def __init__(self, **kwargs):
            recorded["client"] = kwargs
            self.models = SimpleNamespace(generate_content=generate_content)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            recorded["closed"] = True

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key-do-not-display")
    monkeypatch.setenv("GEMINI_MODEL", "configured-test-model")
    return recorded


def test_sdk_uses_selected_model_bounded_request_and_closes_client(monkeypatch):
    recorded = install_fake_sdk(monkeypatch, response=" Gemini connection works. ")
    text = GeminiTextGenerator().generate("test prompt", "test system")
    assert text == "Gemini connection works."
    assert recorded["request"]["model"] == "configured-test-model"
    assert recorded["request"]["contents"] == "test prompt"
    assert recorded["request"]["config"].system_instruction == "test system"
    assert recorded["client"]["http_options"].timeout == 20000
    assert recorded["client"]["http_options"].retry_options.attempts == 1
    assert recorded["closed"]


@pytest.mark.parametrize("provider_code,http_status,error_code", [
    (401, 503, "gemini_auth_failed"), (403, 503, "gemini_auth_failed"),
    (404, 503, "gemini_model_not_found"), (429, 429, "gemini_rate_limited"),
    (500, 502, "gemini_unavailable"),
])
def test_provider_errors_are_actionable_and_do_not_leak_key(monkeypatch, provider_code, http_status, error_code):
    class ProviderError(Exception):
        code = provider_code

    install_fake_sdk(monkeypatch, exception=ProviderError("test-only-key-do-not-display"))
    service = GeminiDemoAssistant()
    with TestClient(create_app(service)) as client:
        response = client.post("/api/chat", json={"question": "Show coverage"})
        assert response.status_code == http_status
        assert response.json()["error"]["code"] == error_code
        assert "test-only-key-do-not-display" not in response.text
        assert not client.get("/api/health").json()["llm_connected"]


def test_timeout_and_empty_reply_are_reported(monkeypatch):
    install_fake_sdk(monkeypatch, exception=TimeoutError("private-provider-detail"))
    with pytest.raises(GeminiError) as error:
        GeminiTextGenerator().generate("test", "test")
    assert error.value.code == "gemini_timeout"
    install_fake_sdk(monkeypatch, response="")
    with pytest.raises(GeminiError) as error:
        GeminiTextGenerator().generate("test", "test")
    assert error.value.code == "gemini_empty_response"


def test_failed_request_resets_connection_indicator():
    service = GeminiDemoAssistant(FakeGenerator())
    request = ChatRequest(question="Show queues")
    service.ask(request)
    assert service.health().llm_connected

    class FailingGenerator:
        def generate(self, *args):
            raise GeminiError("gemini_unavailable", "Test failure")

    service.generator = FailingGenerator()
    with pytest.raises(GeminiError):
        service.ask(request)
    assert not service.health().llm_connected


def test_manual_check_sends_only_a_fixed_test_prompt(monkeypatch, capsys):
    recorded = install_fake_sdk(monkeypatch, response="Gemini connection works.")
    assert check_connection() == 0
    assert recorded["request"]["contents"] == "Reply with exactly: Gemini connection works."
    assert capsys.readouterr().out.strip() == "Gemini connection works."

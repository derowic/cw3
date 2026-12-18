"""Testy usługi bez sieci: atrapa modelu, walidacja wejścia, port, prawdziwy klient na podstawionym transporcie.

Uruchomienie: python -m pytest -q
"""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

import llm_client
import main
import smoke_test
from measure import normalize_url, percentile

VALID_TEXT = "Klient zgłasza, że po zmianie hasła nie może zalogować się do panelu od wczoraj."
FAKE_KEY = "test-key-not-real"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Aplikacja w trybie atrapy: bez klucza i bez sieci."""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODE", raising=False)
    main.get_client.cache_clear()
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()
    main.get_client.cache_clear()


# --- /health ---------------------------------------------------------------


def test_health_reports_fake_mode(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "fake", "model": "fake", "revision": "local"}


def test_health_never_shows_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", FAKE_KEY)
    main.get_client.cache_clear()
    response = TestClient(main.app).get("/health")
    main.get_client.cache_clear()
    assert response.json()["mode"] == "llm"
    assert FAKE_KEY not in response.text


# --- /summarize: poprawne wejście ------------------------------------------


def test_summarize_fake_is_deterministic(client: TestClient) -> None:
    first = client.post("/summarize", json={"text": VALID_TEXT}).json()
    second = client.post("/summarize", json={"text": VALID_TEXT}).json()
    assert first == second
    assert first["mode"] == "fake"
    assert first["summary"].startswith(llm_client.FAKE_PREFIX)


def test_summary_respects_word_limit(client: TestClient) -> None:
    long_text = " ".join(f"słowo{i}" for i in range(200))
    summary = client.post("/summarize", json={"text": long_text}).json()["summary"]
    words = summary.removeprefix(llm_client.FAKE_PREFIX).split()
    assert len(words) == main.SUMMARY_WORDS


# --- /summarize: złe wejście daje 422 --------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {},  # brak pola text
        {"text": ""},  # pusty tekst
        {"text": "za krótko"},  # poniżej MIN_TEXT_CHARS
        {"text": " " * 30},  # same spacje po obcięciu to pusty tekst
        {"text": "x" * (main.MAX_TEXT_CHARS + 1)},  # powyżej limitu
        {"text": 12345678901234567890},  # liczba zamiast tekstu
        {"text": VALID_TEXT, "lang": "pl"},  # nieznane pole
    ],
)
def test_invalid_input_returns_422(client: TestClient, body: dict) -> None:
    assert client.post("/summarize", json=body).status_code == 422


# --- błąd dostawcy modelu ---------------------------------------------------


class BrokenClient:
    mode = "llm"
    model = "broken"

    def summarize(self, text: str, max_words: int) -> llm_client.Summary:
        raise llm_client.LLMError("AuthenticationError")


def test_llm_error_returns_502(client: TestClient) -> None:
    main.app.dependency_overrides[main.get_client] = BrokenClient
    response = client.post("/summarize", json={"text": VALID_TEXT})
    assert response.status_code == main.LLM_ERROR_STATUS
    assert response.json()["detail"] == "LLM error: AuthenticationError"


# --- port --------------------------------------------------------------------


def test_port_from_env() -> None:
    assert main.get_port({"PORT": "8123"}) == 8123


def test_port_default_matches_cloud_run() -> None:
    assert main.get_port({}) == 8080


# --- wybór klienta -----------------------------------------------------------


def test_build_client_without_key_is_fake() -> None:
    assert llm_client.build_client({}).mode == "fake"


def test_build_client_forced_fake_mode() -> None:
    env = {"LLM_API_KEY": FAKE_KEY, "LLM_MODE": "fake"}
    assert llm_client.build_client(env).mode == "fake"


# --- prawdziwy klient na podstawionym transporcie (bez sieci) -------------


def chat_response(content: str) -> dict:
    """Minimalna odpowiedź w formacie chat.completions."""
    return {
        "id": "test",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 7, "total_tokens": 57},
    }


def make_client(handler) -> llm_client.OpenAICompatClient:
    transport = httpx.MockTransport(handler)
    return llm_client.OpenAICompatClient(
        api_key=FAKE_KEY,
        base_url="https://llm.invalid/v1/",
        model="test-model",
        max_retries=0,
        http_client=httpx.Client(transport=transport),
    )


def test_openai_client_reads_summary_and_tokens() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=chat_response("Klient nie może się zalogować."))

    summary = make_client(handler).summarize(VALID_TEXT, max_words=30)
    assert seen["path"].endswith("/chat/completions")
    assert seen["body"]["model"] == "test-model"
    assert summary == llm_client.Summary("Klient nie może się zalogować.", 50, 7)


def test_output_tokens_include_reasoning() -> None:
    """Gemini w warstwie zgodnej z OpenAI: rozumowanie widać tylko w total_tokens."""

    class Usage:
        prompt_tokens, completion_tokens, total_tokens = 15, 18, 175

    assert llm_client.billed_output_tokens(Usage()) == 160


def test_openai_client_rate_limit_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "quota"}})

    with pytest.raises(llm_client.LLMError, match="RateLimitError"):
        make_client(handler).summarize(VALID_TEXT, max_words=30)


# --- percentyl z measure.py -------------------------------------------------


def test_percentile_linear_interpolation() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert percentile(values, 50) == pytest.approx(55.0)
    assert percentile(values, 95) == pytest.approx(95.5)


# --- adres usługi w measure.py i smoke_test.py -------------------------------


@pytest.mark.parametrize("raw", ["", "   ", "/health", "summarizer.run.app"])
def test_bad_url_gives_clear_error(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_url(raw)
    assert smoke_test.run(raw) == 2


def test_url_is_normalized() -> None:
    assert normalize_url(" https://x.a.run.app/ ") == "https://x.a.run.app"


def test_local_smoke_result_does_not_overwrite_cloud_proof() -> None:
    assert smoke_test.result_file("http://127.0.0.1:8123").name == "smoke_wynik_lokalnie.txt"
    assert smoke_test.result_file("https://x.a.run.app").name == "smoke_wynik.txt"


# © Błażej Strus 2026
def test_summarize_with_max_words(client: TestClient) -> None:
    response = client.post("/summarize", json={"text": "a" * 30, "max_words": 10})
    assert response.status_code == 200
    assert response.json()["mode"] == "fake"

def test_summarize_max_words_too_small(client: TestClient) -> None:
    response = client.post("/summarize", json={"text": "a" * 30, "max_words": 2})
    assert response.status_code == 422
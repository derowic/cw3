"""Klient LLM usługi streszczeń (Ćwiczenie 3).

To jedyny plik z konfiguracją modelu: stałe DEFAULT_* poniżej.
Klucz, adres API i nazwę modelu czytamy ze zmiennych środowiskowych:
LLM_API_KEY, LLM_BASE_URL, LLM_MODEL. Klucz nigdy nie trafia do kodu.

Bez klucza (albo z LLM_MODE=fake) działa FakeClient: deterministyczna
odpowiedź bez sieci i jawne pole mode="fake" w odpowiedzi API.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

# Model domyślny. Cena 0,25 USD / 1,50 USD za 1M tokenów wejścia / wyjścia,
# odczyt 2026-11-09, źródło: https://ai.google.dev/gemini-api/docs/pricing
DEFAULT_MODEL = "gemini-3.1-flash-lite"
# Interfejs zgodny z OpenAI w Gemini API. OpenRouter: https://openrouter.ai/api/v1
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

REQUEST_TIMEOUT_S = 20.0  # ile czekamy na jedną odpowiedź modelu
MAX_RETRIES = 2  # pakiet openai sam ponawia 429, 5xx i błędy połączenia
CHARS_PER_TOKEN = 4  # przybliżenie ~4 znaki na token, tylko w trybie atrapy
FAKE_PREFIX = "[ATRAPA]"

MODE_FAKE = "fake"
MODE_LLM = "llm"

SYSTEM_PROMPT = (
    "Streszczasz tekst użytkownika w jego języku. "
    "Odpowiadasz wyłącznie streszczeniem, najwyżej {max_words} słów."
)


class LLMError(RuntimeError):
    """Błąd po stronie dostawcy modelu: zły klucz, limit, timeout, pusta odpowiedź."""


@dataclass(frozen=True)
class Summary:
    """Wynik streszczenia razem z liczbą tokenów (do liczenia kosztu)."""

    text: str
    input_tokens: int
    output_tokens: int  # razem z tokenami rozumowania, bo za nie też płacisz


class SummaryClient(Protocol):
    """Wspólny interfejs atrapy i prawdziwego klienta."""

    mode: str
    model: str

    def summarize(self, text: str, max_words: int) -> Summary: ...


def estimate_tokens(text: str) -> int:
    """Szacunek liczby tokenów w trybie atrapy (~4 znaki na token)."""
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def billed_output_tokens(usage: Any) -> int:
    """Tokeny wyjścia do rozliczenia, razem z tokenami rozumowania (thinking).

    Cena wyjścia obejmuje tokeny rozumowania (https://ai.google.dev/gemini-api/docs/pricing,
    odczyt 2026-11-09). Warstwa zgodna z OpenAI w Gemini API nie wlicza ich do
    completion_tokens, ale wlicza do total_tokens. Bierzemy większą z liczb.
    """
    completion = getattr(usage, "completion_tokens", 0) or 0
    total = getattr(usage, "total_tokens", 0) or 0
    prompt = getattr(usage, "prompt_tokens", 0) or 0
    return max(completion, total - prompt)


def cut_words(text: str, max_words: int) -> str:
    """Zostaw najwyżej max_words słów. Pilnuje limitu niezależnie od modelu."""
    return " ".join(text.split()[:max_words])


class FakeClient:
    """Atrapa modelu: bez sieci, zawsze ta sama odpowiedź dla tego samego wejścia."""

    mode = MODE_FAKE
    model = "fake"

    def summarize(self, text: str, max_words: int) -> Summary:
        summary = cut_words(text, max_words)
        return Summary(
            text=f"{FAKE_PREFIX} {summary}",
            input_tokens=estimate_tokens(text),
            output_tokens=estimate_tokens(summary),
        )


class OpenAICompatClient:
    """Prawdziwy model przez interfejs zgodny z OpenAI (Gemini, OpenRouter i inne)."""

    mode = MODE_LLM

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        max_retries: int = MAX_RETRIES,
        http_client: Any = None,
    ) -> None:
        # Import lokalny: tryb atrapy działa nawet bez pakietu openai.
        from openai import OpenAI

        self.model = model
        self._client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=REQUEST_TIMEOUT_S,
            max_retries=max_retries,
            http_client=http_client,
        )

    def summarize(self, text: str, max_words: int) -> Summary:
        import openai

        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT.format(max_words=max_words)},
                    {"role": "user", "content": text},
                ],
            )
        except openai.APIError as exc:
            # Nazwa klasy wystarczy do diagnozy (np. AuthenticationError, RateLimitError).
            # Nie przekazujemy treści wyjątku dalej: mogłaby zawierać fragment żądania.
            raise LLMError(type(exc).__name__) from exc
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise LLMError("EmptyResponse")
        summary = cut_words(content, max_words)
        usage = response.usage
        return Summary(
            text=summary,
            input_tokens=usage.prompt_tokens if usage else estimate_tokens(text),
            output_tokens=billed_output_tokens(usage) if usage else estimate_tokens(summary),
        )


def build_client(env: Mapping[str, str] | None = None) -> SummaryClient:
    """Wybierz klienta na podstawie zmiennych środowiskowych.

    Brak LLM_API_KEY albo LLM_MODE=fake daje atrapę. W przeciwnym razie
    prawdziwy model z LLM_BASE_URL i LLM_MODEL (albo wartości domyślne).
    """
    env = os.environ if env is None else env
    api_key = env.get("LLM_API_KEY", "").strip()
    if not api_key or env.get("LLM_MODE", "").strip().lower() == MODE_FAKE:
        return FakeClient()
    return OpenAICompatClient(
        api_key=api_key,
        base_url=env.get("LLM_BASE_URL") or DEFAULT_BASE_URL,
        model=env.get("LLM_MODEL") or DEFAULT_MODEL,
    )


# © Błażej Strus 2026

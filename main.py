"""Usługa streszczeń: FastAPI z /health i /summarize (Ćwiczenie 3).

Uruchomienie lokalne (port zawsze z $PORT, domyślnie 8080 jak w Cloud Run):
    export PORT=8123
    python3 -m uvicorn main:app --host 0.0.0.0 --port $PORT
albo:
    PORT=8123 python3 main.py

Uwaga: w jednej linii „PORT=8123 uvicorn ... --port $PORT” nie działa. Powłoka
podstawia $PORT, zanim ustawi zmienną, więc uvicorn dostaje pusty port.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from llm_client import LLMError, SummaryClient, build_client

DEFAULT_PORT = 8080  # Cloud Run podaje port w zmiennej PORT, domyślnie 8080
MIN_TEXT_CHARS = 20  # krótszy tekst nie ma czego streszczać
MAX_TEXT_CHARS = 4000  # górny limit chroni przed kosztownym wejściem
SUMMARY_WORDS = 30  # długość streszczenia w słowach
LLM_ERROR_STATUS = 502  # błąd dostawcy modelu: „zła brama” po naszej stronie

app = FastAPI(title="Summarizer", version="1.0")


class SummarizeRequest(BaseModel):
    """Wejście /summarize. Nieznane pola i za krótki tekst dają 422."""

    # extra="forbid": literówka w nazwie pola nie przechodzi po cichu.
    # str_strip_whitespace: same spacje nie liczą się jako tekst.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=MIN_TEXT_CHARS, max_length=MAX_TEXT_CHARS)
    max_words: int = Field(default=30, ge=5, le=100)


class SummarizeResponse(BaseModel):
    """Wyjście /summarize. Pole mode mówi wprost, czy odpowiadał model, czy atrapa."""

    summary: str
    mode: str
    model: str
    input_tokens: int
    output_tokens: int


@lru_cache(maxsize=1)
def get_client() -> SummaryClient:
    """Jeden klient na proces: tworzony przy pierwszym zapytaniu, potem współdzielony."""
    return build_client()


@app.get("/health")
def health(client: SummaryClient = Depends(get_client)) -> dict[str, str]:
    """Stan usługi. K_REVISION ustawia Cloud Run, lokalnie widzisz „local”."""
    return {
        "status": "ok",
        "mode": client.mode,
        "model": client.model,
        "revision": os.environ.get("K_REVISION", "local"),
    }


@app.post("/summarize", response_model=SummarizeResponse)
def summarize(
    request: SummarizeRequest, client: SummaryClient = Depends(get_client)
) -> SummarizeResponse:
    """Streść tekst. Błąd dostawcy modelu zamieniamy na 502 z nazwą błędu, bez klucza."""
    try:
        result = client.summarize(request.text, request.max_words)
    except LLMError as exc:
        raise HTTPException(status_code=LLM_ERROR_STATUS, detail=f"LLM error: {exc}") from exc
    return SummarizeResponse(
        summary=result.text,
        mode=client.mode,
        model=client.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


def get_port(env: Mapping[str, str] | None = None) -> int:
    """Port z $PORT. Na sztywno wpisany port to najczęstsza przyczyna nieudanego wdrożenia."""
    env = os.environ if env is None else env
    return int(env.get("PORT", DEFAULT_PORT))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=get_port())


# © Błażej Strus 2026

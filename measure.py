"""Pomiar cold startu: pierwsze zapytanie po bezczynności i 10 kolejnych.

Najpierw zapisz przewidywanie w NOTATKI.md, dopiero potem mierz.

Użycie:
    python measure.py URL
    python measure.py URL --predict 3000          # porównaj z przewidywaniem (ms)
    python measure.py URL --idle-minutes 16       # odczekaj, aż instancja wygaśnie

Cloud Run może trzymać bezczynną instancję do 15 minut, dlatego pierwsze
zapytanie świeżo po teście dymnym zwykle trafia w ciepłą instancję.
Tylko biblioteka standardowa.
"""

from __future__ import annotations

import argparse
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

WARM_REQUESTS = 10
TIMEOUT_S = 60
PATH = "/health"  # /health nie woła modelu, więc mierzymy samą usługę, bez kosztu tokenów
SECONDS_PER_MINUTE = 60
MS_PER_SECOND = 1000


def percentile(values: list[float], q: float) -> float:
    """Percentyl z interpolacją liniową (jak domyślnie numpy.percentile)."""
    if not values:
        raise ValueError("pusta lista pomiarów")
    if not 0 <= q <= 100:
        raise ValueError("q spoza zakresu 0–100")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    lower, upper = math.floor(position), math.ceil(position)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def normalize_url(raw: str) -> str:
    """Sprawdza adres usługi. Pusty albo bez http(s):// daje ValueError z podpowiedzią."""
    url = (raw or "").strip().rstrip("/")
    if not url:
        raise ValueError(
            "pusty adres. Ustaw go w tej karcie terminala, np.:\n"
            "  export URL=$(gcloud run services describe summarizer --region=$REGION "
            "--format='value(status.url)')"
        )
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"adres {url!r} musi zaczynać się od https:// albo http://")
    return url


def timed_get(url: str) -> float:
    """Czas jednego GET w milisekundach. Błąd HTTP przerywa pomiar."""
    start = time.perf_counter()
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
        response.read()
    return (time.perf_counter() - start) * MS_PER_SECOND


def wait_idle(minutes: float) -> None:
    """Odczekaj podany czas bez ruchu do usługi, z odliczaniem co minutę."""
    remaining = int(minutes * SECONDS_PER_MINUTE)
    while remaining > 0:
        print(f"bezczynność: zostało {math.ceil(remaining / SECONDS_PER_MINUTE)} min")
        step = min(SECONDS_PER_MINUTE, remaining)
        time.sleep(step)
        remaining -= step


def summarize_run(first_ms: float, warm_ms: list[float]) -> dict[str, float]:
    """Zbierz liczby do raportu: pierwsze, p50, p95 i różnicę pierwsze – p50."""
    p50 = percentile(warm_ms, 50)
    return {
        "first": first_ms,
        "p50": p50,
        "p95": percentile(warm_ms, 95),
        "diff": first_ms - p50,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pomiar cold startu usługi")
    parser.add_argument("url", nargs="?", default="", help="adres usługi, np. $URL")
    parser.add_argument("--predict", type=float, help="twoje przewidywanie pierwszego zapytania (ms)")
    parser.add_argument("--idle-minutes", type=float, default=0, help="ile minut czekać przed pomiarem")
    args = parser.parse_args()

    try:
        normalize_url(args.url)  # zły adres zgłaszamy od razu, przed czekaniem
    except ValueError as exc:
        print(f"BŁĄD: {exc}")
        sys.exit(2)
    if args.predict is None:
        print("UWAGA: brak --predict. Zapisz przewidywanie w NOTATKI.md przed pomiarem.")
    if args.idle_minutes > 0:
        wait_idle(args.idle_minutes)

    url = normalize_url(args.url) + PATH
    first_ms = timed_get(url)
    warm_ms = [timed_get(url) for _ in range(WARM_REQUESTS)]
    stats = summarize_run(first_ms, warm_ms)

    print(f"pierwsze zapytanie: {stats['first']:.0f} ms")
    print(f"ciepłe ({WARM_REQUESTS}): p50 {stats['p50']:.0f} ms, p95 {stats['p95']:.0f} ms")
    print(f"różnica pierwsze – p50: {stats['diff']:.0f} ms")
    if args.predict is not None:
        print(f"przewidywanie: {args.predict:.0f} ms, błąd przewidywania: {stats['first'] - args.predict:.0f} ms")


if __name__ == "__main__":
    try:
        main()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"BŁĄD: pomiar przerwany, usługa nie odpowiada: {exc}")
        sys.exit(1)


# © Błażej Strus 2026

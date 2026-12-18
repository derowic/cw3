"""Test dymny działającej usługi: trzy szybkie sprawdzenia pod podanym adresem.

Użycie:
    python smoke_test.py https://summarizer-xxxx.europe-west1.run.app
    python smoke_test.py http://127.0.0.1:8123

Wynik trafia na ekran i do pliku: smoke_wynik.txt dla adresu publicznego,
smoke_wynik_lokalnie.txt dla 127.0.0.1 i localhost. Plik zawiera datę, adres
i nagłówki odpowiedzi, które pokazują, kto odpowiadał (Cloud Run wysyła
nagłówek „server: Google Frontend”). Oddajesz go razem z kodem.

Tylko biblioteka standardowa: działa w Cloud Shell, Codespaces i lokalnie bez pip.
"""

from __future__ import annotations

import datetime
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

TIMEOUT_S = 60  # pierwsze zapytanie po bezczynności może czekać na cold start
RESULT_FILE = "smoke_wynik.txt"  # dowód dla adresu publicznego
LOCAL_RESULT_FILE = "smoke_wynik_lokalnie.txt"  # próba na 127.0.0.1 nie nadpisuje dowodu z chmury
LOCAL_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0"}
EVIDENCE_HEADERS = ("server", "x-cloud-trace-context", "date")  # kto odpowiedział i kiedy
VALID_TEXT = (
    "Zespół wsparcia przyjął w tym tygodniu 42 zgłoszenia. Większość dotyczyła "
    "logowania do panelu klienta po zmianie hasła. Dwa zgłoszenia opisywały "
    "błędne faktury, które dział finansów skorygował w ciągu doby."
)


LAST_HEADERS: dict[str, str] = {}  # nagłówki odpowiedzi na GET /health, trafiają do pliku wyniku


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


def call(base_url: str, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any, str]:
    """Wyślij zapytanie. Zwraca (kod HTTP, JSON albo None, adres końcowy po przekierowaniach)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        base_url + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            status, raw, final_url = response.status, response.read(), response.geturl()
            headers = response.headers
    except urllib.error.HTTPError as exc:
        status, raw, final_url, headers = exc.code, exc.read(), exc.geturl(), exc.headers
    if path == "/health":
        LAST_HEADERS.clear()
        LAST_HEADERS.update({name: headers.get(name, "brak") for name in EVIDENCE_HEADERS})
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    return status, payload, final_url


def check_health(base_url: str) -> tuple[bool, str]:
    status, payload, final_url = call(base_url, "GET", "/health")
    if payload is None:
        host = urllib.parse.urlparse(final_url).netloc
        return False, f"kod {status}, odpowiedź nie jest JSON (końcowy host: {host}); prywatny port?"
    ok = status == 200 and payload.get("status") == "ok"
    return ok, f"kod {status}, mode={payload.get('mode')}, revision={payload.get('revision')}"


def check_summarize_valid(base_url: str) -> tuple[bool, str]:
    status, payload, _ = call(base_url, "POST", "/summarize", {"text": VALID_TEXT})
    if not isinstance(payload, dict):
        return False, f"kod {status}, odpowiedź nie jest JSON"
    ok = status == 200 and bool(payload.get("summary")) and payload.get("mode") in ("fake", "llm")
    detail = payload.get("detail", "")
    return ok, f"kod {status}, mode={payload.get('mode')} {detail}".rstrip()


def check_summarize_invalid(base_url: str) -> tuple[bool, str]:
    status, _, _ = call(base_url, "POST", "/summarize", {"text": ""})
    return status == 422, f"kod {status} (oczekiwany 422)"


CHECKS = [
    ("GET /health", check_health),
    ("POST /summarize poprawne", check_summarize_valid),
    ("POST /summarize pusty tekst -> 422", check_summarize_invalid),
]


def result_file(base_url: str) -> Path:
    """Plik wyniku: osobny dla prób lokalnych, żeby nie nadpisać dowodu z chmury."""
    host = urllib.parse.urlparse(base_url).hostname or ""
    return Path(LOCAL_RESULT_FILE if host in LOCAL_HOSTS else RESULT_FILE)


def run(base_url: str) -> int:
    """Uruchom wszystkie sprawdzenia, wydrukuj raport i zapisz go do pliku. Zwraca 0, 1 albo 2."""
    try:
        base_url = normalize_url(base_url)
    except ValueError as exc:
        print(f"BŁĄD: {exc}")
        return 2
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [f"url: {base_url}", f"czas: {now}"]
    print("\n".join(lines))
    passed = 0
    for name, check in CHECKS:
        try:
            ok, detail = check(base_url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ok, detail = False, f"brak połączenia: {exc}"
        passed += ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
        print(lines[-1])
    for name in EVIDENCE_HEADERS:
        lines.append(f"naglowek {name}: {LAST_HEADERS.get(name, 'brak')}")
        print(lines[-1])
    verdict = "PASS" if passed == len(CHECKS) else "FAIL"
    lines.append(f"WYNIK: {verdict} ({passed}/{len(CHECKS)})")
    print(lines[-1])
    target = result_file(base_url)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"zapisano: {target}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Użycie: python3 smoke_test.py URL   (np. python3 smoke_test.py \"$URL\")")
        sys.exit(2)
    sys.exit(run(sys.argv[1]))


# © Błażej Strus 2026

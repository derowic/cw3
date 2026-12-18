# Notatki: Ćwiczenie 3

Wypełniasz w trakcie zajęć, krótko. Linie z dwukropkiem na początku (`URL:`, `PRZEWIDYWANIE …:`) czyta sprawdzarka, więc nie zmieniaj ich etykiet, tylko dopisz wartość po dwukropku. Nie wpisuj tu klucza API.

Imię i nazwisko:
Tor: Cloud Run / Codespaces (zostaw jeden)

## 1. Adres usługi

URL:
REGION:

Pełne polecenie wdrożenia, którego użyłeś (bez klucza):

```text

```

## 2. Cold start: przewidywanie (wpisz PRZED pomiarem)

PRZEWIDYWANIE pierwsze zapytanie [ms]:
PRZEWIDYWANIE ciepłe p50 [ms]:

Dlaczego tak (1–2 zdania):

## 3. Cold start: pomiar

Ile minut usługa stała bez ruchu przed pomiarem:

POMIAR pierwsze zapytanie [ms]:
POMIAR ciepłe p50 [ms]:
POMIAR ciepłe p95 [ms]:

Porównanie z przewidywaniem i wyjaśnienie różnicy (2–3 zdania):

## 4. Co poszło źle i jak to naprawiłem

Objaw (cytat jednej linii z komunikatu wdrożenia albo z logu):

```text

```

Przyczyna (1 zdanie, kto nie miał jakiego uprawnienia):

Polecenie naprawy:

```text

```

Inne problemy po drodze (jeśli były): objaw, przyczyna, naprawa.

## 5. Test dymny

Wynik `python3 smoke_test.py "$URL"` zapisuje się sam w `smoke_wynik.txt`. Przepisz linię `WYNIK:` i wartość `revision`. Listę rewizji zapisz przed sprzątaniem do `rewizje.txt` (krok 7):

WYNIK:
REVISION:

## 6. Transfer

Co dodałeś (parametr albo endpoint) i jakie wejście daje 422:

Nazwy rewizji przed i po zmianie (z `gcloud run revisions list`; w torze Codespaces dwa skróty commitów):

## 7. Część zaawansowana (wybrana opcja)

Opcja: Dockerfile / konto serwisowe / wdrożenie z GitHub
Co zrobiłeś i jak sprawdziłeś, że działa (3–5 zdań, polecenia w bloku niżej):

```text

```

## 8. Sprzątanie

Polecenia usunięcia:

```text

```

Dowód (wynik `gcloud run services list --region=…` po usunięciu albo zrzut zatrzymanego Codespace):

```text

```

## 9. Użycie AI

Poziom: rdzeń i transfer A1 (AI jako tutor), część zaawansowana A2 (AI jako współtwórca).
Narzędzie i cel (albo „nie używałem”):
Najważniejsza wskazówka lub fragment odpowiedzi:
Jak sprawdziłem, że wskazówka jest poprawna:

© Błażej Strus 2026

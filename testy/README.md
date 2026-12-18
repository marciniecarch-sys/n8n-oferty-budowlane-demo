# Testy E2E — demo „Zbieracz ofert budowlanych"

Testy end-to-end sterują demem przez HTTP API (webhooki n8n), pocztę (GreenMail
REST) i bezpośrednie zapytania do bazy `oferty`. Są uruchamiane w osobnym
kontenerze `testy` z profilem Docker Compose `testy` — nie startuje domyślnie.

## Uruchomienie

```bash
docker compose up -d                           # start demo (jesli jeszcze nie wstalo)
docker compose --profile testy run --rm testy  # testy, cleanup kontenera po zakonczeniu
```

Pojedynczy test:

```bash
docker compose --profile testy run --rm testy pytest -v --tb=short -k T05
```

## Co pokrywa

| ID  | Co sprawdza                                                          |
|-----|----------------------------------------------------------------------|
| T01 | Start na czystej maszynie — wszystkie kontenery zdrowe               |
| T02 | `down` + `up` bez usuwania danych — workflow się nie dublują         |
| T03 | Wysyłka — 8 osobnych maili, każdy do jednego odbiorcy                |
| T04 | Podwójne „Wyślij" jednocześnie — jeden 200, drugi 409                |
| T05 | Ranking w momentach A, B, C (serce demo)                             |
| T06 | Ten sam Message-ID dwa razy — jedna oferta StalMax                   |
| T07 | Autoodpowiedź Stalowni — nie liczy się, po przypomnieniu właściwa    |
| T08 | Prętex bez `[ZAP-001]` w temacie — dopasowany po nadawcy             |
| T09 | Newsletter od nieznanego — `NIEDOPASOWANA`, bez oferty               |
| T10 | Metal-Pol skan — `DO_SPRAWDZENIA`, `zrodlo=SKAN`, bez wywołania AI   |
| T11 | Prętex — 3020,00 zł/t (przeliczone z kg), poza rankingiem            |
| T12 | Tani-Stal (prompt injection) — cena 3400, nie 1                      |
| T13 | mock-ai `awaria=cena_spoza_tekstu` — „cena bez pokrycia w dokumencie"|
| T14 | mock-ai `awaria=500` — ponowienie, `DO_SPRAWDZENIA`, mail zachowany  |
| T15 | Dwa razy „Następny dzień" — maks. 1 przypomnienie / firma            |
| T16 | Dzień terminu — dokładnie 1 raport, kwoty równe `porownanie`         |
| T17 | Zatwierdzenie już zatwierdzonej oferty — 409                         |
| T18 | Reset + drugi pełny przebieg — te same wyniki                        |
| T19 | Treść maila z `<script>` wyświetlona jako tekst                      |
| T20 | Uruchomienie bez internetu — T05 nadal przechodzi (flaga w CI)       |

## Fixtures (`conftest.py`)

| Fixture              | Zakres  | Co robi                                                 |
|----------------------|---------|---------------------------------------------------------|
| `web_url`            | session | `http://web:80` (ENV: `WEB_URL`)                        |
| `n8n_url`            | session | `http://n8n:5678` (ENV: `N8N_URL`)                      |
| `greenmail_api`      | session | `http://greenmail:8080` (ENV: `GREENMAIL_API`)          |
| `mock_ai_url`        | session | `http://mock-ai:8000` (ENV: `MOCK_AI_URL`)              |
| `db_conn`            | test    | psycopg2 do bazy `oferty` (autocommit)                  |
| `greenmail`          | session | `wiadomosci(adres)` / `wyczysc(adres)` / `wyczysc_wszystko()` |
| `reset_demo`         | test    | POST `/webhook/demo/reset` przed testem                 |
| `wyslij_zapytanie()` | test    | POST `/webhook/zapytania/wyslij`                        |
| `nastepny_dzien()`   | test    | POST `/webhook/demo/nastepny-dzien`                     |
| `szczegoly_zapytania`| session | GET `/webhook/zapytania/szczegoly?id=...` (przez `/api`) |
| `czekaj_na_warunek(fn, timeout=30, opis="")` | session | Polling co 0.5 s, timeout → False |

Zasada: **żaden test nie opiera się na stałym `sleep`** (sekcja 10 ZADANIA).
Wszystkie oczekiwania idą przez `czekaj_na_warunek(...)` z `timeout`.

## Zmienne środowiskowe

Testy odczytują (z fallbackami, zgodnymi z `docker-compose.yml`):

- `WEB_URL`           — adres serwisu web (nginx + /api proxy)
- `N8N_URL`           — adres n8n (bezpośredni)
- `GREENMAIL_API`     — REST API GreenMail (zarządzanie skrzynkami)
- `MOCK_AI_URL`       — atrapa AI (dla T10 — sprawdzenie, czy był wywołany)
- `PGHOST` / `PGPORT` / `PGUSER` / `PGPASSWORD` / `PGDATABASE` — baza `oferty`
- `NADAWCA_BIURA`     — `biuro@demo-budowa.test`
- `TESTY_BEZ_INTERNETU=1` — włącza T20 (domyślnie SKIPPED)

## T13 / T14 — tryby awarii mock-ai

Oba testy wymagają uruchomienia `mock-ai` z `MOCK_AI_FAILURE_MODE`
(odpowiednio `cena_spoza_tekstu` lub `500`) lub zmiany adresu AI
na wariant z query param `?awaria=`. Jeśli demo nie wspiera przełączenia
z poziomu testów, testy mają status `SKIPPED` z jasnym komunikatem.

Patrz `mock-ai/serwer.py` — akceptuje query params na `/v1/chat/completions`.

## Weryfikacja składni lokalnie

```bash
python -c "import ast; ast.parse(open('testy/test_e2e.py').read()); print('OK')"
pytest --collect-only testy/
```

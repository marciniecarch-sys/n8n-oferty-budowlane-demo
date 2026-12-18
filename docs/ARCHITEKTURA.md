# Architektura

Dokument opisuje kontenery, przepływ danych i decyzje techniczne demo
„Zbieracz ofert budowlanych". Specyfikacja referencyjna: [ZADANIE.md](../ZADANIE.md).

## Diagram wysokopoziomowy

```mermaid
flowchart LR
  U[Przegladarka] --> WEB[web: strona demo :8090]
  WEB -- /api --> N8N[n8n v3 :5678]
  N8N <--> DB[(postgres)]
  N8N -- SMTP --> POCZTA[GreenMail: lokalna poczta]
  POCZTA -- IMAP --> N8N
  SYM[symulator: 8 hurtowni] <--> POCZTA
  N8N -- /v1/chat/completions --> AI{Adres AI}
  AI --> MOCK[mock-ai: nagrane odpowiedzi]
  AI -. opcjonalnie .-> OLLAMA[Ollama lub inne API]
```

## Kontenery

| Kontener | Obraz | Rola | Porty | Sieć |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | bazy `n8n` i `oferty` | wewnętrznie 5432 | `siec_oferty` |
| `greenmail` | `greenmail/standalone:2.1.18` | SMTP/IMAP/API | wewnętrznie 3025, 3143, 8080 | `siec_oferty` |
| `n8n` | `n8nio/n8n:3.4.4` | cała logika biznesowa | `127.0.0.1:5678` | `siec_oferty` |
| `web` | `nginx:1.27-alpine` | strona + proxy `/api` | `127.0.0.1:8090` | `siec_oferty` |
| `mock-ai` | zbudowany lokalnie (python:3.12-slim) | atrapa API OpenAI | wewnętrznie 8000 | `siec_oferty` |
| `symulator` | zbudowany lokalnie (python:3.12-slim) | gra rolę 8 hurtowni | brak | `siec_oferty` |
| `testy` | zbudowany lokalnie (python:3.12-slim) | end-to-end, profil `testy` | brak | `siec_oferty` |

### Wolumeny nazwane

| Wolumen | Co trzyma |
|---|---|
| `dane_postgres` | pliki bazy Postgres (obie bazy) |
| `dane_n8n` | katalog `~/.n8n` wewnątrz kontenera n8n (klucze, pliki runtime) |
| `dane_greenmail` | przechowywane skrzynki IMAP między restartami |

### Healthchecki

Serwisy `web` i `symulator` startują dopiero po `condition: service_healthy`
dla `n8n`. Serwis `n8n` czeka na `postgres` i `greenmail`. Dzięki temu
`docker compose up -d` zwraca kontrolę dopiero wtedy, gdy stos jest realnie
użyteczny.

| Serwis | Test | Interwał |
|---|---|---|
| `postgres` | `pg_isready -U postgres -d postgres` | 5 s / 20 prób |
| `greenmail` | `nc -z localhost 3025 && nc -z localhost 3143` | 5 s / 20 prób |
| `n8n` | `wget -qO- http://localhost:5678/healthz` | 10 s / 30 prób, start-period 30 s |
| `web` | `wget -qO- http://localhost/` | 10 s / 10 prób |

## Przepływ danych

### Wysyłka zapytania (workflow 01)

1. Użytkownik klika **Wyślij zapytanie** na stronie.
2. Przeglądarka wysyła `POST /api/zapytania/wyslij` do `web`.
3. nginx proxuje żądanie do webhooka n8n (`http://n8n:5678/webhook/...`).
4. n8n najpierw próbuje zająć zlecenie w transakcji SQL — chroni przed
   podwójnym kliknięciem (409 przy wyścigu).
5. Pętla po ośmiu dostawcach: **osobny** mail SMTP przez `greenmail:3025`.
6. Po każdym mailu zapis `wyslano = now()` w tabeli `odbiorcy`.
7. Status zapytania: `WYSLANE`.

### Odbiór oferty (workflow 02 — serce projektu)

```mermaid
flowchart TD
  A[Nowy mail IMAP] --> B{Message-ID znany?}
  B -- tak --> Z[Koniec]
  B -- nie --> C{Autoodpowiedz?}
  C -- tak --> C1[Zapisz, nie licz jako odpowiedz]
  C -- nie --> D{Dopasowanie: ZAP w temacie, potem nadawca}
  D -- brak --> D1[Niedopasowane]
  D -- jest --> E{Zalacznik?}
  E -- PDF / XLSX --> F[Wyciagnij tekst]
  E -- brak --> G[Tresc maila]
  F --> H{Jest tekst?}
  H -- nie --> S[Skan: do sprawdzenia, bez AI]
  H -- tak --> I[AI: tekst na JSON]
  G --> I
  I --> J[Kontrola schematu i liczb]
  J --> K[(Zapis oferty w jednej transakcji)]
  S --> K
```

Kluczowe mechanizmy:

- **Deduplikacja** przez `INSERT ... ON CONFLICT (message_id) DO NOTHING
  RETURNING`. Brak wiersza = mail już przetworzony, workflow kończy się
  bez skutków ubocznych.
- **Autoodpowiedź** — nagłówek `Auto-Submitted` różny od `no` oznacza, że
  mail nie liczy się jako odpowiedź. Zapisujemy go w `wiadomosci` z typem
  `AUTOODPOWIEDZ`, ale `odbiorcy.odpowiedziano` zostaje NULL.
- **Dopasowanie** priorytetowo po `[ZAP-\d{3}]` w temacie. Jeśli brak,
  fallback na nadawcę **tylko** gdy dostawca ma dokładnie jedno otwarte
  zapytanie. Inaczej `NIEDOPASOWANA`.
- **Skan** — mniej niż 20 znaków tekstu z PDF oznacza brak warstwy tekstowej.
  Nie wołamy AI (byłoby zgadywanie), od razu status `DO_SPRAWDZENIA` z
  powodem „skan bez tekstu".
- **Walidacja po AI (zwykły kod, nie model):** schemat JSON, cena występuje
  w tekście źródłowym, typ ceny jednoznaczny, numery pozycji z zapytania.
  Każda ewentualność kończy się konkretnym powodem w tablicy `powody`.
- **Ponowienie błędu AI:** jedna próba, potem `DO_SPRAWDZENIA`. Mail nigdy
  nie ginie.

### Przypomnienia i raport (workflow 03)

Dwa wyzwalacze:

- Codziennie o 8:00 (Schedule Trigger) — produkcyjny rytm.
- Po `POST /demo/nastepny-dzien` — demo nie czeka na zegar.

Logika korzysta z funkcji SQL `teraz()`, która zwraca `now() + dni_przesuniecia *
'1 day'::interval`. Dzięki temu „Następny dzień" przesuwa całą logikę
terminów, a nie tylko napis na stronie.

### API strony (workflow 04)

- `GET /zapytania/szczegoly?id=ZAP-001` — kompletny snapshot stanu dla
  strony (zapytanie, odbiorcy, porównanie, oferty do sprawdzenia,
  niedopasowane, log).
- `GET /oferty/dokument?id=...` — oryginał załącznika (base64 z tabeli
  `wiadomosci.zalacznik_base64` zdekodowany i serwowany z odpowiednim
  `Content-Type`).
- `GET /demo/status` — tryb AI (demo/własny model) i wirtualna data.

Strona odpytuje `/zapytania/szczegoly` co 2 s. To proste, ale wystarcza —
backend jest w sieci wewnętrznej, a demo pokazuje jedno zapytanie na raz.

### Zatwierdzenie oferty przez człowieka (workflow 05)

`POST /oferty/zatwierdz` i `POST /oferty/odrzuc`. Przyjmuje poprawione
ceny, waliduje po stronie serwera (nie po stronie strony — strona może
kłamać), zapisuje w jednej transakcji. Dopiero status `GOTOWA` wchodzi do
rankingu.

### Sterowanie demo (workflow 06)

- `POST /demo/nastepny-dzien` → `UPDATE ustawienia SET wartosc = (wartosc::int + 1)::text
  WHERE klucz='dni_przesuniecia'`, potem uruchamia workflow 03.
- `POST /demo/reset` → `TRUNCATE` wszystkich tabel biznesowych (ze zresetowaniem
  sekwencji), reinsert danych startowych z `db/002_dane_demo.sql`,
  wyczyszczenie skrzynek przez GreenMail API, reset wewnętrznego stanu
  symulatora.

## Warstwa AI

Węzeł HTTP Request w n8n → `{AI_BASE_URL}/chat/completions`, `temperature=0`,
odpowiedź wymuszona przez JSON Schema. Jeden kształt zapytania pokrywa trzy
tryby:

| Tryb | `AI_BASE_URL` | Koszt |
|---|---|---|
| **demo** (domyślny) | `http://mock-ai:8000/v1` | 0 |
| **Ollama** | `http://host.docker.internal:11434/v1` | 0 |
| **inne API zgodne z OpenAI** | adres dostawcy | wg dostawcy |

`AI_BASE_URL` i `AI_MODEL` są przekazywane do n8n przez środowisko. Jeśli
okaże się, że węzeł Code nie ma dostępu do `process.env` ([SPRAWDŹ]), wtedy
`start.sh` zapisuje je do tabeli `ustawienia` i workflow czyta je stamtąd.

Na Linuksie potrzebny jest `extra_hosts: host.docker.internal:host-gateway`
(skonfigurowane w `docker-compose.yml`), żeby kontener n8n mógł sięgnąć
po Ollamę uruchomioną na hoście.

## Sieć

Jedna sieć Docker `siec_oferty`. Komunikacja wewnętrzna po nazwach serwisów
(`n8n`, `postgres`, `greenmail`, `mock-ai`). Na zewnątrz wystawione
wyłącznie dwa porty, oba na `127.0.0.1`:

- `8090` → `web` (strona + proxy `/api`)
- `5678` → `n8n` (edytor workflow)

Porty można zmienić w `.env` (`PORT_WEB`, `PORT_N8N`). `.env` nie jest
wymagany — demo działa z wartościami domyślnymi w `docker-compose.yml`.

## Bezpieczeństwo demo

- Hasła logowania do n8n są **jawne w README** z dopiskiem „tylko lokalnie".
  To demo — chowanie haseł w repo, które ma je w kodzie, byłoby teatrem.
- Klucz szyfrujący n8n (`N8N_ENCRYPTION_KEY`) jest jawny i oznaczony jako
  demo. W prawdziwym wdrożeniu generowany losowo i trzymany w sekretach.
- GreenMail działa **bez uwierzytelniania** (`-Dgreenmail.auth.disabled`).
  To świadoma decyzja — poczta nigdy nie wychodzi poza sieć Docker.
- Porty nie są dostępne poza `localhost`.
- Skan sekretów przez `gitleaks` w CI blokuje przypadkowe commity kluczy
  produkcyjnych.

**Nie wystawiać demo do internetu**, nawet przez tunel ngrok czy
Cloudflare. Strona nie ma uwierzytelniania.

## Wersjonowanie

| Obraz | Wersja | Dlaczego przypięta |
|---|---|---|
| `n8nio/n8n` | `3.4.4` | polecenia `publish:workflow` mają być kiedyś wycofane |
| `greenmail/standalone` | `2.1.18` | konkretne API 8080 i zachowanie Auto-Submitted |
| `postgres` | `16-alpine` | stabilna LTS, funkcja `teraz()` kompatybilna |
| `nginx` | `1.27-alpine` | wystarczająca do proxy `/api` |
| `python` | `3.12-slim` | wspólny bazowy dla `mock-ai`, `symulator`, `testy` |

Nigdy `latest` — demo w repozytorium portfolio musi dać ten sam wynik za
rok co dzisiaj.

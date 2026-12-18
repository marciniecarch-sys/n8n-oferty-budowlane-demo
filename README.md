[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![n8n](https://img.shields.io/badge/n8n-3.4.4-EA4B71?logo=n8n&logoColor=white)](https://n8n.io)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

# n8n Construction Offers Collector

Demo automatyzacji procesu zbierania ofert handlowych w firmie budowlanej. Kierownik budowy wysyła jedno zapytanie o stal zbrojeniową do ośmiu hurtowni, a n8n odbiera odpowiedzi w różnych formatach (PDF, XLSX, treść maila, skan), parsuje je przez AI, pilnuje duplikatów i brutta-netta, przypomina milczącym i buduje uczciwy ranking. **100% open source, uruchamia się jedną komendą, zero kont zewnętrznych.**

![demo](docs/demo.png)

> **TODO:** zrzut ekranu / GIF nagrać po stabilizacji fali C.

---

## Scenariusz demo (A → B → C)

Jedno zapytanie **ZAP-001** o stal zbrojeniową (trzy pozycje: pręt fi 12, pręt fi 8, siatki) idzie do ośmiu zmyślonych hurtowni. Odpowiedzi spływają w trzech falach:

| Fala | Moment | Co się dzieje | Ranking po fali |
|---|---|---|---|
| **A** | po pierwszych odpowiedziach | odpowiada 6 z 8 firm, 2 milczą, 2 wątpliwe (skan + brutto) | Hurt-Bud → StalMax → Tani-Stal |
| **B** | kliknięcie "Następny dzień" | milczące firmy dostają przypomnienie; Stalownia Północ odpowiada i **okazuje się najtańsza** | Stalownia Północ → Hurt-Bud → StalMax → Tani-Stal |
| **C** | ręczne zatwierdzenie wątpliwych | człowiek potwierdza skan Metal-Pola i przeliczony brutto ŻelBetu | Stalownia Północ → Hurt-Bud → ŻelBet → StalMax → Metal-Pol → Tani-Stal |

**Wyniki (kwoty netto w zł, wyliczone w SQL, nie przez AI):**

| Firma | Towar | Transport | Razem |
|---|---|---|---|
| Stalownia Północ | 19 690,00 | 0,00 | **19 690,00** |
| Hurt-Bud | 19 480,00 | 350,00 | **19 830,00** |
| ŻelBet | 19 690,00 | 200,00 | **19 890,00** |
| StalMax | 19 969,00 | 0,00 | **19 969,00** |
| Metal-Pol | 20 077,00 | 0,00 | **20 077,00** |
| Tani-Stal | 21 530,00 | 500,00 | **22 030,00** |
| Prętex | 16 182,00 (2 z 3 poz.) | nie podano | **poza rankingiem** |
| Cicha Hurtownia | – | – | **brak odpowiedzi** |

Prętex ma najniższą sumę, ale brakuje mu jednej pozycji i kwoty transportu — dlatego **nie wygrywa**. Pokazywanie go jako zwycięzcy to typowy błąd porównywarek w Excelu.

---

## Co pokazuje projekt

1. **Orchestracja n8n** — 7 workflow (wysyłka, odbiór, przypomnienia, raport, API, sprawdzanie przez człowieka, sterowanie), nazwy węzłów po polsku, Sticky Note przy każdej sekcji.
2. **Parsowanie AI z walidacją** — model wyciąga ceny z dokumentu, a Python/SQL sprawdza czy **każda liczba naprawdę występuje w tekście źródłowym**. Odporność na prompt injection.
3. **Odbiór i dopasowanie maili (IMAP)** — po `Message-ID`, numerze `ZAP-xxx` w temacie, nadawcy, nagłówku `Auto-Submitted`; duplikaty blokowane w bazie.
4. **Workflow automation end-to-end** — od webhooka do raportu PDF, w tym wirtualny zegar demo (przycisk "Następny dzień").
5. **Docker Compose z 7 kontenerami** — Postgres, GreenMail, n8n, mock-AI, symulator, nginx, testy — jedno `up -d` i działa.
6. **Jednolite API dla modeli AI** — ten sam węzeł HTTP Request obsługuje atrapę, Ollamę i dowolne API zgodne z OpenAI (zmienia się tylko adres).
7. **Human-in-the-loop** — skan i oferta z brutto trafiają do osoby, która potwierdza lub poprawia. SQL jest jedynym źródłem prawdy dla rankingu.

---

## Architektura

```text
                   ┌─────────────────────┐
                   │  przeglądarka       │
                   │  http://localhost:  │
                   │         8090        │
                   └──────────┬──────────┘
                              │ /api/* (proxy)
                   ┌──────────▼──────────┐
                   │  web (nginx)        │
                   │  strona HTML + JS   │
                   └──────────┬──────────┘
                              │
          ┌───────────────────▼────────────────────┐
          │  n8n v3.4.4 — 7 workflow               │
          │  http://localhost:5678                 │
          └───┬──────────┬──────────┬──────────┬───┘
              │ SQL      │ SMTP     │ IMAP     │ HTTP
              │          │          │          │
   ┌──────────▼───┐  ┌───▼──────────▼───┐  ┌───▼────────┐
   │  postgres    │  │  greenmail       │  │  mock-ai   │
   │  16 (n8n +   │  │  2.1.18          │  │  FastAPI   │
   │   oferty)    │  │  SMTP+IMAP+API   │  │  nagrane   │
   └──────────────┘  └───▲──────────▲───┘  └────────────┘
                         │          │
                   ┌─────▼──────────▼─────┐
                   │  symulator           │
                   │  Python, 8 hurtowni  │
                   └──────────────────────┘

   + kontener `testy` (profil, nie startuje domyślnie)
```

| # | Kontener | Rola |
|---|---|---|
| 1 | `postgres` | dwie bazy: `n8n` (metadane) i `oferty` (dane biznesowe + widok `porownanie`) |
| 2 | `greenmail` | lokalny serwer SMTP (3025) + IMAP (3143) + API (8080) — maile nigdy nie wychodzą na zewnątrz |
| 3 | `n8n` | cała logika biznesowa, workflow importowane automatycznie przy pierwszym starcie |
| 4 | `web` | nginx + czysty HTML/CSS/JS, bez bundlera; proxy `/api` do webhooków n8n |
| 5 | `mock-ai` | FastAPI udający OpenAI; szuka numeru oferty w tekście i zwraca nagraną odpowiedź |
| 6 | `symulator` | Python, co 2 s sprawdza skrzynki 8 hurtowni i odpowiada według `scenariusze.yml` |
| 7 | `testy` | pytest end-to-end, profil `testy`, uruchamiany osobno |

Pełny opis: [`docs/ARCHITEKTURA.md`](docs/ARCHITEKTURA.md).

---

## Uruchomienie (3 kroki)

**Wymagania:** Docker Desktop (Windows/macOS) lub Docker Engine (Linux), ≥ 4 GB RAM dla Dockera, wolne porty `8090` i `5678` na `localhost`.

```bash
git clone https://github.com/marciniecarch-sys/n8n-oferty-budowlane.git
cd n8n-oferty-budowlane
docker compose up -d
```

Po ok. 30–60 s (gdy wszystkie kontenery zgłoszą `healthy`) otwórz:

- **Strona demo:** <http://localhost:8090>
- **Edytor n8n:** <http://localhost:5678>
- **Lokalna skrzynka pocztowa (GreenMail):** <http://localhost:8080>

**Logowanie do n8n** (jawne, tylko do demo lokalnego):

| Pole | Wartość |
|---|---|
| E-mail | `demo@demo-budowa.test` |
| Hasło | `demo-haslo-tylko-lokalnie` |

Plik `.env` **nie jest wymagany**. Zatrzymanie: `docker compose down` (dane zostają) lub `docker compose down -v` (kasuje też wolumeny).

---

## Co jest w repo

```text
n8n-oferty-budowlane/
├── README.md                 # ten plik
├── README.en.md              # krótka wersja angielska
├── ZADANIE.md                # pełna specyfikacja projektu
├── LICENSE                   # MIT (tylko własny kod)
├── docker-compose.yml        # 7 kontenerów, wersje przypięte
├── .env.example              # wszystkie zmienne są opcjonalne
├── .gitattributes            # LF dla skryptów (ważne na Windows)
├── db/                       # schemat SQL + dane startowe
├── n8n/
│   ├── start.sh              # entrypoint: import workflow + credentials
│   ├── credentials/          # szablony poświadczeń (SMTP, IMAP, Postgres, AI)
│   └── workflows/            # 7 plików JSON
├── mock-ai/                  # FastAPI + nagrania odpowiedzi
├── symulator/                # Python, 8 hurtowni, scenariusze.yml
├── web/                      # nginx.conf + public/ (HTML/CSS/JS)
├── dane/
│   ├── generuj.py            # generator PDF/XLSX/skanów
│   └── oferty/               # gotowe dokumenty (commit, żeby demo działało od razu)
├── testy/                    # pytest end-to-end (T01–T20)
├── docs/
│   ├── ARCHITEKTURA.md
│   ├── DECYZJE.md
│   └── obrazy/
└── .github/workflows/        # CI (uruchamianie testów na push)
```

---

## Technologie

| Warstwa | Narzędzie | Wersja | Uwaga |
|---|---|---|---|
| Orchestracja | **n8n** | 3.4.4 | Sustainable Use License (osobny obraz) |
| Baza danych | **PostgreSQL** | 16-alpine | widok `porownanie` jako źródło prawdy |
| Poczta testowa | **GreenMail** | 2.1.18 | SMTP+IMAP+API, maile zostają lokalnie |
| Atrapa AI | **FastAPI** (Python) | 3.12 | API zgodne z OpenAI |
| Symulator hurtowni | **Python** + imaplib/smtplib | 3.12 | 8 ról, scenariusze w YAML |
| Frontend | **Vanilla HTML/CSS/JS** + nginx | 1.27-alpine | bez bundlera, bez CDN |
| Konteneryzacja | **Docker Compose** | v2 | `name: oferty-budowlane` |
| CI | **GitHub Actions** | — | uruchamia T01–T20 na push |
| Opcjonalny model AI | **Ollama** lub dowolne API OpenAI-compatible | — | zmienia się tylko `AI_BASE_URL` |

---

## Status

**Projekt demo portfolio.** Scenariusz A i B działają end-to-end, fala C (ręczne zatwierdzanie) w trakcie dopieszczania. Nie wystawiać do internetu — strona nie ma uwierzytelniania, hasła są jawne z założenia (to demo lokalne). Nie wdrażać do produkcji bez pełnego przeglądu bezpieczeństwa.

---

## Licencja

Kod tego repozytorium: **MIT**. Zobacz [LICENSE](LICENSE).

Obraz `n8nio/n8n` pobierany przy uruchomieniu jest dystrybuowany na zasadach **n8n Sustainable Use License** (<https://docs.n8n.io/n8n-community-license/community-license/license-faq>). Pozostałe obrazy (`postgres`, `greenmail`, `nginx`, `python`) mają własne, standardowe licencje open source.

Projekt powstał z pomocą agenta AI według własnej specyfikacji (`ZADANIE.md`); treść decyzji, strukturę projektu i kod przeszedł autor.

---

## Autor

**mgr inż. arch. Emil Marciniec**
Architekt z uprawnieniami bez ograniczeń, konsultant BIM + AI.

- GitHub: [@marciniecarch-sys](https://github.com/marciniecarch-sys)
- LinkedIn: [Emil Marciniec](https://www.linkedin.com/in/emil-marciniec/)

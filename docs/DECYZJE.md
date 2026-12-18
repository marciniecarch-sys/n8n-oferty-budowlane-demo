# DECYZJE.md — log decyzji projektowych

Chronologia najnowsze → najstarsze. Każda decyzja: **Co + Dlaczego + Co
odrzuciliśmy**. Znacznik **[SPRAWDŹ]** = wymaga potwierdzenia w oficjalnej
dokumentacji przed użyciem (inni agenci uzupełnią).

---

## 2026-12-17 — Infrastruktura root projektu

### Wersje obrazów (wszystkie przypięte, nigdy `latest`)

| Obraz | Wersja | Źródło | Status |
|---|---|---|---|
| `n8nio/n8n` | `3.4.4` | <https://blog.n8n.io/n8n-v3-is-here/> | **[SPRAWDŹ]** czy to najnowsza stabilna w dniu budowy |
| `greenmail/standalone` | `2.1.18` | <https://greenmail-mail-test.github.io/greenmail/> | **[SPRAWDŹ]** czy obraz pod tym tagiem jest publiczny |
| `postgres` | `16-alpine` | oficjalny obraz Dockera | OK — stabilna LTS |
| `python` | `3.12-slim` | oficjalny obraz Dockera | OK — używany w `mock-ai`, `symulator`, `testy` |
| `nginx` | `1.27-alpine` | oficjalny obraz Dockera | OK — serwuje stronę |

**Dlaczego przypinamy:** polecenia `publish:workflow` i import CLI w n8n mają
zostać kiedyś wycofane. Bez przypięcia wersji demo zacznie się psuć w dniu,
w którym n8n to zrobi.

### Logowanie do n8n — zmiennymi środowiskowymi, nie przez formularz

- `N8N_INSTANCE_OWNER_MANAGED_BY_ENV=true`
- `N8N_INSTANCE_OWNER_EMAIL=demo@demo-budowa.test`
- `N8N_INSTANCE_OWNER_PASSWORD_HASH` = bcrypt hasła `demo-haslo-tylko-lokalnie`

**Dlaczego:** import workflow CLI wymaga **istniejącego** użytkownika. Bez
konfiguracji właściciela zmienną pierwszy start pyta o rejestrację w
przeglądarce i wszystkie importy w `start.sh` padają.

**Pułapki:**
- `$` w hashu bcrypt zapisany w `docker-compose.yml` wymaga escapowania na
  `$$`. Pominięcie = Docker Compose interpretuje `$2b`, `$10` jako zmienne
  i podmienia je na pusty string → hasło nie działa.
- **[SPRAWDŹ]** czy `N8N_INSTANCE_OWNER_PASSWORD_HASH` to dokładna nazwa
  w v3.4.4 — dokumentacja wymienia tę zmienną, ale warto zweryfikować przed
  uruchomieniem.

### Klucz szyfrujący jawny, nie z pliku sekretów

`N8N_ENCRYPTION_KEY=demo-klucz-tylko-lokalnie-32-bajty`

**Dlaczego:** demo lokalne. Chowanie klucza, który i tak leży w repo, byłoby
teatrem bezpieczeństwa. W README jest wyraźnie oznaczony jako demo.

### Dwie bazy w jednym kontenerze Postgres

- `n8n` (user `n8n` / `n8n-demo`) — metadane n8n (workflow, executions)
- `oferty` (user `oferty` / `oferty-demo`) — dane biznesowe (zapytania,
  oferty, wiadomości, log)

**Dlaczego dwie:** separacja cyklu życia. Reset demo czyści tylko bazę
`oferty`, baza `n8n` zostaje nietknięta. Bez rozdziału każdy reset
wymagałby reimportu workflow.

**Odrzucone:** osobny kontener Postgres dla n8n → nadmiarowe dla demo,
dwie bazy w jednym procesie wystarczają.

**Utworzenie użytkowników i baz:** robi to agent odpowiedzialny za `db/` —
skrypt `db/000_init.sql` lub `db/000_init.sh` wykona się automatycznie przy
pierwszym starcie Postgres (volume `./db:/docker-entrypoint-initdb.d:ro`).

### Porty tylko na `127.0.0.1`

```yaml
ports:
  - "127.0.0.1:8090:80"   # web
  - "127.0.0.1:5678:5678" # n8n
```

**Dlaczego:** demo z jawnymi hasłami nigdy nie może przypadkiem trafić do
internetu, nawet gdy ktoś uruchomi je na serwerze z publicznym IP.

Porty `greenmail` (3025 SMTP, 3143 IMAP, 8080 API) są dostępne **wyłącznie
w sieci Docker `siec_oferty`** — bez ekspozycji na host. Wyjątek: do
podglądu skrzynek w GreenMail API (<http://localhost:8080>) trzeba dopisać
mapowanie — na razie opisane w README, nie wystawione domyślnie, żeby nie
kolidować z innymi lokalnymi usługami.

**Odrzucone:** `0.0.0.0` → demo mogłoby być widoczne w sieci LAN.

### Compose MUSI działać bez `.env`

Wszystkie zmienne w `docker-compose.yml` mają wartości domyślne
(`${PORT_WEB:-8090}`, `${POSTGRES_ADMIN_PASSWORD:-postgres-demo}`, ...).

**Dlaczego:** T01 w specyfikacji — start na czystej maszynie, bez `.env`.
Osoba, która pobierze repo, ma wklepać trzy komendy i widzieć działające
demo, nie tabelę zmiennych do uzupełnienia.

### `.gitattributes` z `*.sh text eol=lf`

**Dlaczego:** `n8n/start.sh` jest entrypointem kontenera. Windows domyślnie
konwertuje końce linii na CRLF, co psuje interpreter (`/bin/sh^M: not found`).
To potwierdzony błąd, który zatrzymuje demo przy pierwszym `docker compose
up` na Windows.

### CI przez GitHub Actions

- Trigger: każdy `push` i `pull_request`.
- Etapy: skan sekretów (gitleaks) → `docker compose --profile testy up
  --abort-on-container-exit --exit-code-from testy`.
- Odznaka w README dopiero po pierwszym zielonym przebiegu.

**Dlaczego gitleaks przed testami:** jeśli ktoś przypadkiem commitnie
prawdziwy klucz API, pipeline pada natychmiast, zamiast ciągnąć 15 min
testów i puszczać sekret dalej.

**[SPRAWDŹ]** składnia `--profile testy` w Compose v2 — na dzień 2026-12-17
powinno działać, ale warto potwierdzić w tej wersji Docker Engine, której
użyje GitHub Actions runner `ubuntu-latest`.

### Licencja: MIT, ale tylko na własny kod

- Kod repo → MIT, copyright Emil Marciniec 2026.
- Obraz `n8nio/n8n` → **Sustainable Use License** (link w README i LICENSE).
  Nie kopiujemy kodu ani logo n8n.
- Pozostałe obrazy → standardowe licencje open source (Postgres,
  nginx, GreenMail Apache 2.0, Python PSF).

**Odrzucone:** Apache 2.0 → MIT jest krótszy i równie dobry dla portfolio,
patent grant nie jest nam potrzebny w tym zakresie.

### Autor repo

**mgr inż. arch. Emil Marciniec** — GitHub `marciniecarch-sys`.

E-mail nie trafia do repo (zgodnie z regułą globalną — tylko GitHub handle).

---

## Rozstrzygnięcia [SPRAWDŹ] — 2026-12-17 (agent-n8n-workflows)

### 1. `n8n publish:workflow` — składnia w v3 — ROZSTRZYGNIĘTE

**Źródło:** <https://docs.n8n.io/deploy/host-n8n/configure-n8n/use-the-command-line>

- **Import:** `n8n import:workflow --separate --input=<dir>` (folder z `*.json`).
  Imported workflows są domyślnie **nieaktywne**.
- **Aktywacja:** `n8n publish:workflow --id=<ID>` — publikuje bieżącą
  wersję draftu. **Brak flagi `--all`** — trzeba iterować po ID.
- **`n8n update:workflow --id=<ID> --active=true`** — **DEPRECATED** od
  n8n 2.0, usunięte w przyszłości. Nie używać.
- **Restart:** NIE jest potrzebny jeśli `N8N_USE_WORKFLOW_PUBLICATION_SERVICE=true`
  (domyślne) — zmiana jest wykrywana w ciągu ~15 sek przez worker. Jeśli
  `false` — wymagany restart. **Decyzja:** zostawiamy domyślne `true`,
  `start.sh` i tak restartuje n8n po bootstrap, więc workflow są aktywne
  natychmiast po exec.
- **`--activeState=fromJson`** (opcja do `import:workflow`) — działa TYLKO
  w multi-main / queue mode. Nasze demo to single instance → używamy
  `publish:workflow` po imporcie.
- **Pułapka:** cron triggery wcześniej aktywnego workflow mogą działać
  dalej po reimporcie, dopóki n8n się nie zrestartuje. Dlatego `start.sh`
  robi `kill -TERM && exec n8n start` po bootstrap.

### 2. IMAP node — nagłówki `Auto-Submitted` — ROZSTRZYGNIĘTE WSTĘPNIE

**Źródło:** <https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.emailimap/>

Dokumentacja node'u **Email Trigger (IMAP)** nie dokumentuje ścieżek JSON
dla nagłówków, ale wymienia parametr **Format**:

- **`RAW`** — pełny mail jako base64url w `raw`, bez `payload`
- **`Resolved`** — pełny mail sparsowany (używa `mailparser.simpleParser`),
  załączniki jako binary data
- **`Simple`** — uproszczony, bez inline attachments

**Decyzja:** używamy **Format: Resolved** + **Download Attachments: true**.
Spodziewana ścieżka nagłówka: `$json.headers['auto-submitted']` (klucze
lowercase, zgodnie z `simpleParser`). Dostępne też `message-id`,
`in-reply-to`, `from`, `to`, `subject`.

**Fallback:** jeśli `$json.headers['auto-submitted']` nie działa po
pierwszym teście — Code node parsuje `$binary.raw` lub `$json.rawHeaders`.
Workflow 02 ma zawarty Code node "Wyciągnij nagłówki", który obsłuży oba
warianty: najpierw próbuje `headers[]`, jeśli puste → parsuje surowe
nagłówki regexem.

**Status:** rozstrzygnięte wstępnie, do weryfikacji przy pierwszym
uruchomieniu. Node ma fallback.

### 3. Code node — dostęp do `process.env` — ROZSTRZYGNIĘTE

**Źródło:** <https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/use-environment-variables/security.md>

- Domyślnie ZABLOKOWANY: `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`
- Dostęp wymaga: **`N8N_BLOCK_ENV_ACCESS_IN_NODE=false`**
- Obejmuje zarówno `process.env.X` w Code node, jak i `{{$env.X}}` w
  wyrażeniach pól.
- `NODE_FUNCTION_ALLOW_BUILTIN` / `NODE_FUNCTION_ALLOW_EXTERNAL` — to
  moduły (`require()`), nie env vars.

**Decyzja:** W `docker-compose.yml` ustawiamy
`N8N_BLOCK_ENV_ACCESS_IN_NODE=false` i w HTTP Request używamy
`{{$env.AI_BASE_URL}}`. Dodatkowo `AI_BASE_URL` i `AI_MODEL` są
duplikowane w tabeli `oferty.ustawienia` — tak że workflow może odczytać
je zarówno z env, jak i z bazy (SET + SELECT jako fallback).

### 4. `greenmail/standalone:2.1.18` — ROZSTRZYGNIĘTE

**Źródło:** <https://hub.docker.com/r/greenmail/standalone/tags>

- Obraz **jest publicznie dostępny** (potwierdzone na Docker Hub),
  współdzieli digest z `latest`.
- 2.1.18 jest najnowszym stabilnym 2.1.x na dzień 2026-12-17.
- Domyślne porty (setup.test.all): **IMAP 3143, SMTP 3025, API 8080**.
- Domyślnie: `-Dgreenmail.auth.disabled` ustawione — każde hasło działa.
- `GREENMAIL_OPTS` i `GREENMAIL_ADDITIONAL_OPTS` do konfiguracji.

### 5. `nc` w `python:3.12-slim` — ROZSTRZYGNIĘTE

**Źródło:** `python:3.12-slim` to debian-slim, bez standardowych narzędzi
sieciowych (confirmed via Docker Hub README).

**Decyzja:** Zamiast `nc` używamy w healthcheck:

```yaml
healthcheck:
  test: ["CMD", "python", "-c", "import socket; s=socket.socket(); s.settimeout(2); s.connect(('localhost', 8000)); s.close()"]
```

Alternatywa: `apt-get install -y netcat-openbsd` w Dockerfile dodaje
~1 MB ale wprowadza dodatkową zależność. Wariant z socket jest czystszy.

---

## Historia zmian

| Data | Co | Kto |
|---|---|---|
| 2026-12-17 | Infrastruktura root (Compose, .env, .gitattributes, LICENSE, README, docs, CI) | agent-root |
| 2026-12-17 | n8n workflow + bootstrap (start.sh, Dockerfile, 4 credentials, 7 workflow), rozstrzygnięcie 5 [SPRAWDŹ] | agent-n8n-workflows |

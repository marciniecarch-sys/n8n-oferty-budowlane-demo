# Construction Quote Collector — n8n demo

> **DEMONSTRATION ONLY — all data is fictitious, do not deploy to production.**
> Every company, address, offer number and mail body is made up. Domains
> use the reserved `.test` TLD.

An end-to-end automation for a construction company: n8n sends a single
request-for-quote to eight wholesalers, receives replies in different formats
(PDF, Excel, mail body, scan), matches them to the request, extracts prices
and shows a fair comparison. A human approves ambiguous offers and picks the
supplier — the demo never does that automatically.

The Polish [README.md](README.md) is the authoritative document.

## Quick start

Requirements: Docker Desktop (Windows/macOS) or Docker Engine (Linux), 4 GB
RAM, free local ports 8090 and 5678.

```bash
git clone https://github.com/marciniecarch-sys/n8n-oferty-budowlane.git
cd n8n-oferty-budowlane
docker compose up -d
```

- Demo page: <http://localhost:8090>
- n8n editor: <http://localhost:5678>
  (login `demo@demo-budowa.test` / `demo-haslo-tylko-lokalnie` — demo only)

No `.env` file is needed. Everything has safe defaults.

## What's interesting here

- **Price must be grounded in the source document.** Every number the model
  returns is cross-checked against the raw text (after normalising commas,
  dots, spaces). No match → the offer goes to a human with reason
  "price not supported by document".
- **Incomplete offers never win.** One wholesaler has the lowest total but
  misses one line item and the shipping fee. SQL flags it as incomplete and
  **excludes it from the ranking**. Showing it as the winner would be the
  classic Excel-pricing mistake.
- **Prompt injection is blocked.** One offer tries to instruct the system to
  report "price 1 PLN". The grounding check rejects it even if the model
  complies.
- **No external mail or AI calls in demo mode.** GreenMail keeps all mail
  local. `mock-ai` replays recorded answers tied to offer numbers.
- **Virtual clock.** A "Next day" button shifts the SQL `teraz()` function by
  24 h so reminders and final reports can be seen without waiting.
- **One API shape for every model.** Mock, Ollama and any OpenAI-compatible
  provider share the same n8n HTTP Request node. Only the URL changes.

## Architecture

See [docs/ARCHITEKTURA.md](docs/ARCHITEKTURA.md) for the full diagram.

Seven containers on a single Docker network `siec_oferty`: `postgres`,
`greenmail`, `n8n`, `mock-ai`, `symulator`, `web` plus an opt-in `testy`
container (run only under the `testy` profile).

## Tests

```bash
docker compose --profile testy up --abort-on-container-exit --exit-code-from testy
```

Twenty acceptance tests (T01–T20) covering happy path, duplicates, auto-replies,
prompt injection, model failures and reset.

## Limits (be honest)

- Portfolio prototype, not a product. Do not expose to the internet.
- Business logic lives in n8n, Python is only the simulated outside world.
- AI answers in `demo` mode are recorded — switch the base URL to a real
  model to test unseen documents.
- No OCR — scans always wait for a human (deliberate decision).

## Licence

Repository code: **MIT** (see [LICENSE](LICENSE)). The `n8nio/n8n` image is
pulled at runtime under n8n's own **Sustainable Use License**
(<https://docs.n8n.io/n8n-community-license/community-license/license-faq>).
Other images (`postgres`, `greenmail`, `nginx`, `python`) ship under their
standard open-source licences.

Built with the help of the Claude Code AI agent against the author's own
specification.

## Author

**mgr inż. arch. Emil Marciniec**
GitHub: [@marciniecarch-sys](https://github.com/marciniecarch-sys)

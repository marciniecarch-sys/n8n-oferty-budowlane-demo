"""
mock-ai: serwer udajacy OpenAI API (chat/completions).

Zasada krytyczna (sekcja 7 ZADANIA):
    "Nie moze zgadywac ani udawac, ze czyta."

Ten serwer NIGDY nie proboje wyciagac liczb z tekstu. Zwraca wylacznie:
  - nagrana odpowiedz z pliku nagrania/<numer>.json, jesli tresc uzytkownika
    zawiera numer oferty w postaci OF/XX/NNN,
  - lub poprawny, pusty wynik z uwaga "tryb demo zna tylko dokumenty
    przykladowe" (gdy brak numeru albo brak pliku).

Tryby awarii, wlaczane query param (uzywane tylko przez testy T13 i T14):
  ?awaria=cena_spoza_tekstu -> zwraca cene 9999 (ktorej nie ma w tekscie),
  ?awaria=500               -> zwraca HTTP 500.

Format odpowiedzi jest zgodny ze schemata OpenAI (choices[0].message.content),
gdzie content to STRING zawierajacy JSON wyniku ekstrakcji.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Konfiguracja logow
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s mock-ai %(message)s",
)
log = logging.getLogger("mock-ai")

# ---------------------------------------------------------------------------
# Sciezki
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
NAGRANIA_DIR = BASE_DIR / "nagrania"

# ---------------------------------------------------------------------------
# Numer oferty w tekscie, np. OF/SM/114
# Zgodnie ze specyfikacja regex: OF/[A-Z]{2}/\d{3}
# ---------------------------------------------------------------------------

RE_NUMER_OFERTY = re.compile(r"OF/[A-Z]{2}/\d{3}")

# ---------------------------------------------------------------------------
# Pusty wynik (tryb demo nie zna dokumentu)
# ---------------------------------------------------------------------------

PUSTY_WYNIK: dict[str, Any] = {
    "pozycje": [],
    "transport": {"kwota": None, "typ": None, "vat": None},
    "termin_dostawy": None,
    "waznosc": None,
    "uwagi": "tryb demo zna tylko dokumenty przykladowe",
}

# Wynik dla trybu awarii "cena_spoza_tekstu" - cena 9999 ktorej w tekscie nie ma.
# Sluzy do testu T13: n8n ma to wykryc i oznaczyc oferte jako DO_SPRAWDZENIA.
AWARIA_CENA_SPOZA_TEKSTU: dict[str, Any] = {
    "pozycje": [
        {
            "nr": 1,
            "cena": 9999,
            "jm": "t",
            "typ_ceny": "NETTO",
            "vat": None,
            "cytat": "cena sfabrykowana przez AI (test T13)",
        }
    ],
    "transport": {"kwota": 0, "typ": "NETTO", "vat": None},
    "termin_dostawy": None,
    "waznosc": None,
    "uwagi": None,
}

# ---------------------------------------------------------------------------
# Modele wejsciowe (zgodne z OpenAI chat/completions, okrojone do uzytku n8n)
# ---------------------------------------------------------------------------


class Wiadomosc(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[dict[str, Any]] | None = None


class ZapytanieChat(BaseModel):
    model: str
    messages: list[Wiadomosc]
    temperature: float | None = 0.0
    response_format: dict[str, Any] | None = None
    # pozostale pola OpenAI akceptujemy po cichu (bez walidacji)

    class Config:
        extra = "allow"


# ---------------------------------------------------------------------------
# Pomocnicze
# ---------------------------------------------------------------------------


def _tekst_z_content(content: Any) -> str:
    """OpenAI dopuszcza content jako string lub liste partow. Sklejamy do stringa."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        czesci: list[str] = []
        for part in content:
            if isinstance(part, dict):
                tekst = part.get("text") or part.get("content") or ""
                if isinstance(tekst, str):
                    czesci.append(tekst)
        return "\n".join(czesci)
    return str(content)


def _ostatnia_wiadomosc_user(messages: list[Wiadomosc]) -> str:
    for msg in reversed(messages):
        if msg.role == "user":
            return _tekst_z_content(msg.content)
    return ""


def _nazwa_pliku(numer: str) -> str:
    """OF/SM/114 -> OF_SM_114.json"""
    return numer.replace("/", "_") + ".json"


def _wczytaj_nagranie(numer: str) -> dict[str, Any] | None:
    sciezka = NAGRANIA_DIR / _nazwa_pliku(numer)
    if not sciezka.is_file():
        return None
    try:
        with sciezka.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        log.error("nie moge wczytac %s: %s", sciezka, exc)
        return None


def _odpowiedz_openai(wynik: dict[str, Any], model: str) -> dict[str, Any]:
    """Opakowanie w strukture zgodna z OpenAI chat/completions."""
    content = json.dumps(wynik, ensure_ascii=False)
    return {
        "id": "mockai-demo",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        },
    }


# ---------------------------------------------------------------------------
# FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(
    title="mock-ai",
    description="Nagrane odpowiedzi AI dla demo n8n-oferty-budowlane. "
    "Nie zgaduje, nie udaje, ze czyta.",
    version="1.0.0",
)


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "serwis": "mock-ai",
        "info": "Udaje OpenAI chat/completions. Zwraca wylacznie nagrane odpowiedzi.",
        "endpoint": "POST /v1/chat/completions",
    }


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, zapytanie: ZapytanieChat) -> JSONResponse:
    awaria = request.query_params.get("awaria")

    # Tryb awarii 500 (T14): twardy blad HTTP
    if awaria == "500":
        log.warning("tryb awarii: zwracam HTTP 500 (test T14)")
        raise HTTPException(status_code=500, detail="mock-ai awaria 500 (test T14)")

    tekst_user = _ostatnia_wiadomosc_user(zapytanie.messages)
    dopasowanie = RE_NUMER_OFERTY.search(tekst_user)
    numer = dopasowanie.group(0) if dopasowanie else None

    # Tryb awarii cena_spoza_tekstu (T13): zwracamy cene 9999, ktorej w tekscie nie ma.
    # Celowo robimy to niezaleznie od znalezionego numeru - test T13 sprawdza, czy
    # workflow n8n wykryje, ze AI zmyslilo cene.
    if awaria == "cena_spoza_tekstu":
        log.warning(
            "tryb awarii: cena_spoza_tekstu (test T13), numer=%s",
            numer or "brak",
        )
        return JSONResponse(_odpowiedz_openai(AWARIA_CENA_SPOZA_TEKSTU, zapytanie.model))

    if numer is None:
        log.info("brak numeru oferty w tekscie - zwracam pusty wynik")
        return JSONResponse(_odpowiedz_openai(PUSTY_WYNIK, zapytanie.model))

    nagranie = _wczytaj_nagranie(numer)
    if nagranie is None:
        log.info("numer %s znaleziony, ale brak pliku - zwracam pusty wynik", numer)
        return JSONResponse(_odpowiedz_openai(PUSTY_WYNIK, zapytanie.model))

    log.info("numer %s -> plik %s", numer, _nazwa_pliku(numer))
    return JSONResponse(_odpowiedz_openai(nagranie, zapytanie.model))

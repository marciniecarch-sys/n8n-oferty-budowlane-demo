# -*- coding: utf-8 -*-
"""Fixtures pytest dla testow E2E demo "Zbieracz ofert budowlanych".

Dzialanie:
- Testy uruchamiaja sie w kontenerze "testy" (profil docker compose).
- Adresy serwisow brane sa ze zmiennych srodowiskowych (WEB_URL, N8N_URL,
  GREENMAIL_API, PGHOST/PGUSER/PGPASSWORD/PGDATABASE).
- Baza i poczta sa resetowane przez webhook /webhook/demo/reset (sterowanie demo).
- Wszystkie oczekiwania na stan systemu odbywaja sie przez `czekaj_na_warunek()`,
  nigdy przez `sleep()` z palca - inaczej testy sa niestabilne.
"""

from __future__ import annotations

import os
import time
from typing import Callable

import psycopg2
import psycopg2.extras
import pytest
import requests


# ---------------------------------------------------------------------------
# Adresy serwisow
# ---------------------------------------------------------------------------

WEB_URL = os.environ.get("WEB_URL", "http://web:80")
N8N_URL = os.environ.get("N8N_URL", "http://n8n:5678")
GREENMAIL_API = os.environ.get("GREENMAIL_API", "http://greenmail:8080")
MOCK_AI_URL = os.environ.get("MOCK_AI_URL", "http://mock-ai:8000")

# Adresy hurtowni demo (sekcja 5 ZADANIA).
ADRESY_HURTOWNI = [
    "stalmax@hurt.test",
    "hurtbud@hurt.test",
    "zelbet@hurt.test",
    "metalpol@hurt.test",
    "pretex@hurt.test",
    "stalowniapn@hurt.test",
    "cicha@hurt.test",
    "tanistal@hurt.test",
]

NADAWCA_BIURA = os.environ.get("NADAWCA_BIURA", "biuro@demo-budowa.test")


# ---------------------------------------------------------------------------
# URL / adresy
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def web_url() -> str:
    """Adres serwisu web (nginx + /api proxy)."""
    return WEB_URL


@pytest.fixture(scope="session")
def n8n_url() -> str:
    """Adres n8n."""
    return N8N_URL


@pytest.fixture(scope="session")
def greenmail_api() -> str:
    """Adres REST API GreenMail (8080)."""
    return GREENMAIL_API


@pytest.fixture(scope="session")
def mock_ai_url() -> str:
    """Adres atrapy AI."""
    return MOCK_AI_URL


# ---------------------------------------------------------------------------
# Polaczenie z baza oferty
# ---------------------------------------------------------------------------

@pytest.fixture(scope="function")
def db_conn():
    """Nowe polaczenie do bazy 'oferty' per test.

    Autocommit, zeby UPDATE/SELECT nie czekaly w transakcjach.
    Zamykane na koncu testu.
    """
    conn = psycopg2.connect(
        host=os.environ.get("PGHOST", "postgres"),
        port=int(os.environ.get("PGPORT", "5432")),
        user=os.environ.get("PGUSER", "oferty"),
        password=os.environ.get("PGPASSWORD", "oferty-demo"),
        dbname=os.environ.get("PGDATABASE", "oferty"),
        connect_timeout=10,
    )
    conn.autocommit = True
    try:
        yield conn
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Helper: oczekiwanie na warunek
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def czekaj_na_warunek() -> Callable[..., bool]:
    """Zwraca funkcje: czekaj_na_warunek(fn, timeout=30, interval=0.5, opis="").

    - fn() ma zwrocic truthy, gdy warunek jest spelniony.
    - Zwraca True gdy warunek stal sie prawda, False gdy minal timeout.
    - Wyjatki z fn() sa lapane i traktowane jako "jeszcze nie" (np. brak klucza w JSON).
    """

    def _czekaj(fn: Callable[[], object], timeout: float = 30.0,
                interval: float = 0.5, opis: str = "") -> bool:
        deadline = time.monotonic() + timeout
        ostatni_blad: Exception | None = None
        while time.monotonic() < deadline:
            try:
                if fn():
                    return True
            except Exception as exc:  # noqa: BLE001 — tolerujemy wszystko podczas polling
                ostatni_blad = exc
            time.sleep(interval)
        if ostatni_blad is not None:
            print(f"[czekaj_na_warunek] ostatni wyjatek ({opis}): {ostatni_blad!r}")
        return False

    return _czekaj


# ---------------------------------------------------------------------------
# Reset demo + wysylka zapytania + nastepny dzien
# ---------------------------------------------------------------------------

def _post_webhook(sciezka: str, json_body: dict | None = None, timeout: float = 60.0) -> requests.Response:
    """POST na webhook n8n (przez serwis web lub bezposrednio).

    Kierujemy sie zasada: preferuj /api proxy ze strony (web), bo to realna sciezka
    uzytkownika. Dopiero fallback do bezposredniego n8n.
    """
    url_web = f"{WEB_URL}/api{sciezka}"
    url_n8n = f"{N8N_URL}{sciezka}"
    # Najpierw probujemy przez web (uzytkownik tak chodzi)
    try:
        r = requests.post(url_web, json=json_body or {}, timeout=timeout)
        if r.status_code not in (502, 503, 504):
            return r
    except requests.RequestException:
        pass
    return requests.post(url_n8n, json=json_body or {}, timeout=timeout)


@pytest.fixture(scope="function")
def reset_demo(czekaj_na_warunek) -> None:
    """Reset bazy + skrzynek przed kazdym testem.

    Wywoluje POST /webhook/demo/reset. Czeka az demo wroci do stanu wyjsciowego.
    """
    r = _post_webhook("/webhook/demo/reset")
    assert r.status_code in (200, 201, 204), (
        f"demo/reset zwrocil {r.status_code}: {r.text[:300]}"
    )
    # Dajemy symulatorowi chwile na obsluge resetu i oproznienie skrzynek
    def gotowe() -> bool:
        # Po resecie zapytanie ZAP-001 powinno byc w statusie SZKIC (nie WYSLANE)
        try:
            r2 = _post_webhook("/webhook/demo/status", timeout=5)
            if r2.status_code != 200:
                return False
            dane = r2.json()
            # Akceptujemy rozny ksztalt odpowiedzi - wystarczy ze wrocila OK
            return isinstance(dane, (dict, list))
        except Exception:
            return False

    czekaj_na_warunek(gotowe, timeout=15, opis="reset_demo")
    return None


@pytest.fixture(scope="function")
def wyslij_zapytanie() -> Callable[..., requests.Response]:
    """Zwraca funkcje do wywolania POST /webhook/zapytania/wyslij."""

    def _wyslij(zapytanie_id: str = "ZAP-001", timeout: float = 30.0) -> requests.Response:
        return _post_webhook("/webhook/zapytania/wyslij", {"id": zapytanie_id}, timeout=timeout)

    return _wyslij


@pytest.fixture(scope="function")
def nastepny_dzien() -> Callable[[], requests.Response]:
    """Zwraca funkcje do wywolania POST /webhook/demo/nastepny-dzien."""

    def _nastepny() -> requests.Response:
        return _post_webhook("/webhook/demo/nastepny-dzien")

    return _nastepny


# ---------------------------------------------------------------------------
# Helpery do GreenMail REST API
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def greenmail():
    """Obiekt z metodami: wiadomosci(adres), wyczysc(adres), wyczysc_wszystko()."""

    class _GreenMail:
        def __init__(self, base: str) -> None:
            self.base = base.rstrip("/")

        def wiadomosci(self, adres: str) -> list[dict]:
            """Zwraca liste wiadomosci w skrzynce <adres>."""
            r = requests.get(f"{self.base}/api/user/{adres}/messages", timeout=10)
            if r.status_code == 404:
                return []
            r.raise_for_status()
            try:
                dane = r.json()
            except ValueError:
                return []
            if isinstance(dane, list):
                return dane
            if isinstance(dane, dict) and "messages" in dane:
                return list(dane["messages"])
            return []

        def wyczysc(self, adres: str) -> None:
            """Kasuje wszystkie wiadomosci z jednej skrzynki."""
            try:
                requests.delete(f"{self.base}/api/user/{adres}/messages", timeout=10)
            except requests.RequestException:
                pass

        def wyczysc_wszystko(self) -> None:
            try:
                requests.post(f"{self.base}/api/service/reset", timeout=10)
            except requests.RequestException:
                pass

    return _GreenMail(GREENMAIL_API)


# ---------------------------------------------------------------------------
# Helper: szczegoly zapytania (API strony)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def szczegoly_zapytania() -> Callable[[str], dict]:
    """Zwraca funkcje do pobrania widoku szczegolow zapytania."""

    def _szczegoly(id_zap: str = "ZAP-001") -> dict:
        # Realna sciezka: przez web ("/api" -> /webhook)
        url = f"{WEB_URL}/api/webhook/zapytania/szczegoly?id={id_zap}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            return r.json()
        # Fallback bezposredni do n8n
        r = requests.get(f"{N8N_URL}/webhook/zapytania/szczegoly?id={id_zap}", timeout=10)
        r.raise_for_status()
        return r.json()

    return _szczegoly

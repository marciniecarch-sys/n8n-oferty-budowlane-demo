"""Symulator osmiu hurtowni dla demo n8n 'Zbieracz ofert budowlanych'.

Co 2s (konfigurowalne) sprawdza 8 skrzynek IMAP w GreenMail. Dla kazdego maila
od biuro@demo-budowa.test odpowiada wedlug scenariuszy w scenariusze.yml.

Zasady z sekcji 8 zadania:
- NIE zaglada do bazy. Komunikacja tylko mailem.
- Odpowiada WYLACZNIE na maile od NADAWCA_BIURA.
- Kazda odpowiedz ma: In-Reply-To, References, wlasny stabilny Message-ID
  zawierajacy numer przebiegu demo (bump po resecie -> inne ID -> test T18).
- duplikat=true -> ten sam Message-ID wyslany 2x (test T06).
- autoodpowiedz -> naglowek Auto-Submitted (test T07).
- Stalownia Polnoc: autoreply na zapytanie, oferta dopiero na przypomnienie.
- Cicha: zero odpowiedzi.
- SYMULATOR_OPOZNIENIE=0 -> bez opoznienia (testy).
"""
from __future__ import annotations

import email
import email.policy
import email.utils
import imaplib
import os
import random
import smtplib
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import yaml

from stan import flaga_reset, wczytaj_stan, zapisz_stan

# ---- Konfiguracja ze zmiennych srodowiskowych ----------------------------

GREENMAIL_HOST = (
    os.environ.get("GREENMAIL_HOST")
    or os.environ.get("SMTP_HOST")
    or "greenmail"
)
SMTP_PORT = int(os.environ.get("SMTP_PORT", "3025"))
IMAP_HOST = os.environ.get("IMAP_HOST", GREENMAIL_HOST)
IMAP_PORT = int(os.environ.get("IMAP_PORT", "3143"))

OFERTA_DIR = Path(os.environ.get("OFERTA_DIR", "/dane/oferty"))
SCENARIUSZE_PATH = Path(os.environ.get("SCENARIUSZE", "/app/scenariusze.yml"))
STAN_DIR = Path(os.environ.get("STAN_DIR", "/app/stan"))
STAN_PATH = Path(os.environ.get("STAN_PATH", str(STAN_DIR / "stan.json")))
NADAWCA_BIURA = os.environ.get("NADAWCA_BIURA", "biuro@demo-budowa.test").lower()

POLL_SEK = int(os.environ.get("SYMULATOR_POLL_SEKUNDY", "2"))

# Opoznienie odpowiedzi: zakres losowy 2..15s (specyfikacja).
# SYMULATOR_OPOZNIENIE=0 -> zero opoznienia (dla testow).
# SYMULATOR_OPOZNIENIE=<liczba> -> stale opoznienie (debug).
# Pusta/niezdefiniowana -> losowy zakres z scenariuszy lub 2..15.
OPOZN_RAW = os.environ.get("SYMULATOR_OPOZNIENIE", "").strip()
OPOZN_MIN = 2
OPOZN_MAX = 15
OPOZN_WYMUSZONE: int | None = None
if OPOZN_RAW != "":
    try:
        _v = int(OPOZN_RAW)
        OPOZN_WYMUSZONE = _v
        OPOZN_MIN = _v
        OPOZN_MAX = _v
    except ValueError:
        pass


# ---- Logowanie -----------------------------------------------------------

def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{ts}] {msg}", flush=True)


# ---- Scenariusze ---------------------------------------------------------

def wczytaj_scenariusze() -> dict[str, Any]:
    with open(SCENARIUSZE_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---- Decyzja: zapytanie czy przypomnienie --------------------------------

def czy_przypomnienie(temat: str) -> bool:
    if not temat:
        return False
    t = temat.lower()
    return ("przypomnienie" in t) or ("reminder" in t)


def wybierz_odpowiedz(
    konf_dostawcy: dict[str, Any], is_przypomnienie: bool
) -> list[dict[str, Any]] | None:
    """Zwraca liste regul odpowiedzi (albo None = cisza).

    Logika:
    - gdy is_przypomnienie: szukamy na_przypomnienie,
    - gdy pierwszy mail:    szukamy na_zapytanie.
    Jesli brak klucza -> None (dostawca milczy w tej sytuacji, np. 'cicha').
    """
    if is_przypomnienie:
        regulki = konf_dostawcy.get("na_przypomnienie")
    else:
        regulki = konf_dostawcy.get("na_zapytanie")
    if not regulki:
        return None
    return list(regulki)


# ---- Budowanie odpowiedzi ------------------------------------------------

def _rozwiaz_sciezke_zalacznika(wartosc: str) -> Path:
    """Scieżke z YAML (/dane/oferty/foo.pdf) mapujemy na realna lokalizacje
    w kontenerze. Jesli plik nie istnieje pod wartoscia doslowna -
    szukamy po nazwie w OFERTA_DIR."""
    p = Path(wartosc)
    if p.exists():
        return p
    kandydat = OFERTA_DIR / p.name
    if kandydat.exists():
        return kandydat
    # zostawiamy p — wywolujacy dostanie FileNotFoundError z pelna informacja
    return p


def przygotuj_tresc(
    regulka: dict[str, Any],
) -> tuple[str, str, list[tuple[str, bytes]]]:
    """Zwraca (temat, body_tekst, [(nazwa_pliku, bytes)])."""
    temat = str(regulka.get("temat", "Re: zapytanie"))
    body = str(regulka.get("tresc", ""))
    zalaczniki: list[tuple[str, bytes]] = []
    typ = regulka.get("typ")

    if typ in ("pdf", "xlsx"):
        p = _rozwiaz_sciezke_zalacznika(str(regulka["zalacznik"]))
        zalaczniki.append((p.name, p.read_bytes()))
    elif typ == "tresc_z_pliku":
        p = _rozwiaz_sciezke_zalacznika(str(regulka["plik"]))
        body = p.read_text(encoding="utf-8")
    elif typ == "autoodpowiedz":
        # body + temat beda uzyte wprost, bez zalacznika
        pass
    else:
        log(f"OSTRZEZENIE: nieznany typ reguly '{typ}' — wysylam sam tekst")

    return temat, body, zalaczniki


def zbuduj_message_id(przebieg: int, licznik: int, adres_dostawcy: str) -> str:
    uz, _, dom = adres_dostawcy.partition("@")
    if not dom:
        dom = "hurt.test"
    return f"<przebieg{przebieg}-msg{licznik}-{uz}@{dom}>"


def wyslij_mail(
    nadawca: str,
    do: str,
    temat: str,
    body: str,
    zalaczniki: list[tuple[str, bytes]],
    naglowki_extra: dict[str, str],
    message_id: str,
) -> None:
    msg = EmailMessage()
    msg["From"] = nadawca
    msg["To"] = do
    msg["Subject"] = temat
    msg["Message-ID"] = message_id
    msg["Date"] = email.utils.formatdate(localtime=False)
    for k, v in naglowki_extra.items():
        msg[k] = v
    msg.set_content(body or "", charset="utf-8")
    for nazwa, dane in zalaczniki:
        n = nazwa.lower()
        if n.endswith(".pdf"):
            msg.add_attachment(
                dane, maintype="application", subtype="pdf", filename=nazwa
            )
        elif n.endswith(".xlsx"):
            msg.add_attachment(
                dane,
                maintype="application",
                subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                filename=nazwa,
            )
        else:
            msg.add_attachment(
                dane,
                maintype="application",
                subtype="octet-stream",
                filename=nazwa,
            )
    with smtplib.SMTP(GREENMAIL_HOST, SMTP_PORT, timeout=30) as s:
        s.send_message(msg)


# ---- IMAP ----------------------------------------------------------------

def otworz_imap(email_adres: str) -> imaplib.IMAP4:
    """GreenMail akceptuje dowolne poswiadczenia (login=hasło=email)."""
    m = imaplib.IMAP4(IMAP_HOST, IMAP_PORT)
    m.login(email_adres, email_adres)
    m.select("INBOX")
    return m


def zbierz_wszystkie_wiadomosci(
    m: imaplib.IMAP4,
) -> list[tuple[str, email.message.Message]]:
    """Zwraca liste (uid, message) ze skrzynki. Deduplikacja po Message-ID
    nastepuje wyzej — tutaj zwracamy wszystko."""
    wyniki: list[tuple[str, email.message.Message]] = []
    typ, dane = m.uid("search", None, "ALL")
    if typ != "OK" or not dane or not dane[0]:
        return wyniki
    for uid in dane[0].split():
        typ2, dane2 = m.uid("fetch", uid, "(RFC822)")
        if typ2 != "OK" or not dane2:
            continue
        raw = None
        for frag in dane2:
            if isinstance(frag, tuple) and len(frag) >= 2 and isinstance(frag[1], (bytes, bytearray)):
                raw = bytes(frag[1])
                break
        if raw is None:
            continue
        wiad = email.message_from_bytes(raw, policy=email.policy.default)
        wyniki.append((uid.decode(errors="replace"), wiad))
    return wyniki


# ---- Petla glowna --------------------------------------------------------

def resetuj_jesli_potrzeba(stan: dict[str, Any]) -> bool:
    """Reset: flaga w pliku (STAN_DIR/reset.flag) albo 'reset_needed' w stan.json.
    Efekt: bump przebiegu, nowe Message-IDs dla nastepnych odpowiedzi."""
    flaga = flaga_reset(STAN_DIR)
    chce_reset = bool(stan.pop("reset_needed", False)) or flaga.exists()
    if not chce_reset:
        return False
    stan["przebieg"] = int(stan.get("przebieg", 1)) + 1
    stan["licznik_msg"] = 0
    stan["obslugiwane"] = {}
    stan["kolejka"] = []
    if flaga.exists():
        try:
            flaga.unlink()
        except OSError:
            pass
    log(f"=== RESET -> nowy przebieg #{stan['przebieg']} ===")
    return True


def obsluz_mail(
    klucz: str,
    konf: dict[str, Any],
    wiad: email.message.Message,
    stan: dict[str, Any],
) -> None:
    frm = email.utils.parseaddr(str(wiad.get("From", "")))[1].lower()
    if frm != NADAWCA_BIURA:
        return  # ignorujemy inne zrodla

    orig_mid = str(wiad.get("Message-ID", "")).strip()
    temat = str(wiad.get("Subject", "") or "")

    przebieg = int(stan.get("przebieg", 1))
    obs = stan.setdefault("obslugiwane", {}).setdefault(
        klucz,
        {"przebieg": przebieg, "przetworzone": [], "liczba_zapytan": 0},
    )
    # Jesli stan niosl obslugiwane z poprzedniego przebiegu — wyczysc.
    if obs.get("przebieg") != przebieg:
        obs["przebieg"] = przebieg
        obs["przetworzone"] = []
        obs["liczba_zapytan"] = 0

    if orig_mid and orig_mid in obs["przetworzone"]:
        return  # juz zareagowalismy na ten konkretny mail

    is_przypomnienie = czy_przypomnienie(temat)
    # Fallback: nawet jesli slowo 'przypomnienie' nie padlo w temacie,
    # ale to kolejny mail od biura do tej hurtowni — traktujemy jako przypomnienie.
    if not is_przypomnienie and int(obs.get("liczba_zapytan", 0)) > 0:
        is_przypomnienie = True

    regulki = wybierz_odpowiedz(konf, is_przypomnienie)
    etap = "przypomnienie" if is_przypomnienie else "zapytanie"
    if not regulki:
        log(f"[{klucz}] mail '{temat[:40]}' ({etap}) -> cisza (brak reguly)")
        obs["przetworzone"].append(orig_mid)
        obs["liczba_zapytan"] = int(obs.get("liczba_zapytan", 0)) + 1
        return

    # Wyliczenie opoznienia
    if OPOZN_MAX == 0:
        delay = 0
    elif OPOZN_WYMUSZONE is not None:
        delay = OPOZN_WYMUSZONE
    elif "opoznienie_sek" in konf and konf["opoznienie_sek"] is not None:
        delay = int(konf["opoznienie_sek"])
    else:
        delay = random.randint(OPOZN_MIN, OPOZN_MAX)

    duplikat = bool(konf.get("duplikat", False)) and not is_przypomnienie

    kolejka = stan.setdefault("kolejka", [])
    for reg in regulki:
        kolejka.append(
            {
                "send_at": time.time() + delay,
                "dostawca_klucz": klucz,
                "dostawca_email": konf["email"],
                "dostawca_nazwa": konf.get("nazwa", klucz),
                "regulka": reg,
                "orig_mid": orig_mid,
                "duplikat": duplikat,
            }
        )
        log(
            f"[{klucz}] zaplanowano odpowiedz typ={reg.get('typ')} za {delay}s "
            f"(etap={etap}, duplikat={duplikat})"
        )

    obs["przetworzone"].append(orig_mid)
    obs["liczba_zapytan"] = int(obs.get("liczba_zapytan", 0)) + 1


def wykonaj_wyslanie(item: dict[str, Any], stan: dict[str, Any]) -> None:
    klucz = item["dostawca_klucz"]
    adres = item["dostawca_email"]
    nazwa = item["dostawca_nazwa"]
    reg = item["regulka"]
    orig_mid = item.get("orig_mid", "")

    temat, body, zal = przygotuj_tresc(reg)

    naglowki: dict[str, str] = {}
    if orig_mid:
        naglowki["In-Reply-To"] = orig_mid
        naglowki["References"] = orig_mid
    if reg.get("typ") == "autoodpowiedz":
        naglowki["Auto-Submitted"] = str(
            reg.get("naglowek_auto_submitted", "auto-replied")
        )

    stan["licznik_msg"] = int(stan.get("licznik_msg", 0)) + 1
    mid = zbuduj_message_id(int(stan.get("przebieg", 1)), stan["licznik_msg"], adres)

    nadawca_header = f"{nazwa} <{adres}>"
    wyslij_mail(nadawca_header, NADAWCA_BIURA, temat, body, zal, naglowki, mid)
    log(
        f"[{klucz}] WYSLANO '{temat[:50]}' mid={mid} typ={reg.get('typ')} "
        f"zal={[z[0] for z in zal]}"
    )

    if item.get("duplikat"):
        wyslij_mail(nadawca_header, NADAWCA_BIURA, temat, body, zal, naglowki, mid)
        log(f"[{klucz}] WYSLANO DUPLIKAT (ten sam mid={mid}) — test T06")


def jedna_iteracja(dostawcy: dict[str, Any], stan: dict[str, Any]) -> None:
    resetuj_jesli_potrzeba(stan)

    for klucz, konf in dostawcy.items():
        adres = konf.get("email")
        if not adres:
            continue
        try:
            m = otworz_imap(adres)
        except Exception as e:
            log(f"[{klucz}] IMAP blad: {type(e).__name__}: {e}")
            continue
        try:
            maile = zbierz_wszystkie_wiadomosci(m)
            for _uid, wiad in maile:
                try:
                    obsluz_mail(klucz, konf, wiad, stan)
                except Exception as e:
                    log(
                        f"[{klucz}] BLAD przy obsludze maila: "
                        f"{type(e).__name__}: {e}"
                    )
        finally:
            try:
                m.close()
            except Exception:
                pass
            try:
                m.logout()
            except Exception:
                pass

    teraz = time.time()
    nowa_kolejka: list[dict[str, Any]] = []
    for item in stan.get("kolejka", []):
        if item.get("send_at", 0) <= teraz:
            try:
                wykonaj_wyslanie(item, stan)
            except FileNotFoundError as e:
                log(
                    f"BLAD wysylki dla {item.get('dostawca_klucz')}: "
                    f"brak pliku zalacznika: {e}"
                )
            except Exception as e:
                log(
                    f"BLAD wysylki dla {item.get('dostawca_klucz')}: "
                    f"{type(e).__name__}: {e}"
                )
        else:
            nowa_kolejka.append(item)
    stan["kolejka"] = nowa_kolejka

    zapisz_stan(stan, STAN_PATH)


def main() -> int:
    log(
        f"symulator start: SMTP={GREENMAIL_HOST}:{SMTP_PORT} "
        f"IMAP={IMAP_HOST}:{IMAP_PORT}"
    )
    log(
        f"opoznienie: {OPOZN_MIN}..{OPOZN_MAX}s "
        f"(wymuszone={OPOZN_WYMUSZONE}), poll co {POLL_SEK}s"
    )
    log(f"nadawca biura: {NADAWCA_BIURA}")
    log(f"katalog ofert: {OFERTA_DIR}  stan: {STAN_PATH}")

    try:
        scen = wczytaj_scenariusze()
    except Exception as e:
        log(f"FATAL: nie mozna wczytac scenariuszy {SCENARIUSZE_PATH}: {e}")
        return 2

    dostawcy = scen.get("dostawcy") or {}
    log(f"wczytano dostawcow: {len(dostawcy)} ({', '.join(dostawcy.keys())})")

    stan = wczytaj_stan(STAN_PATH)
    stan.setdefault("przebieg", 1)
    stan.setdefault("licznik_msg", 0)
    stan.setdefault("obslugiwane", {})
    stan.setdefault("kolejka", [])
    zapisz_stan(stan, STAN_PATH)

    while True:
        try:
            jedna_iteracja(dostawcy, stan)
        except KeyboardInterrupt:
            log("KeyboardInterrupt -> stop")
            return 0
        except Exception as e:
            log(f"BLAD w iteracji: {type(e).__name__}: {e}")
        time.sleep(POLL_SEK)


if __name__ == "__main__":
    sys.exit(main())

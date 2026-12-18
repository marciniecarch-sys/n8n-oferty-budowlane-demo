"""Zapis i odczyt stanu symulatora w JSON.

Atomic write: zapis do pliku tymczasowego w tym samym katalogu + os.replace,
zeby reset (test T18) albo awaria w trakcie zapisu nie zostawily uszkodzonego pliku.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def wczytaj_stan(sciezka: str | os.PathLike) -> dict[str, Any]:
    """Wczytaj stan z JSON. Brak pliku lub zepsuty JSON -> pusty slownik."""
    p = Path(sciezka)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        return {}
    try:
        tekst = p.read_text(encoding="utf-8")
        if not tekst.strip():
            return {}
        return json.loads(tekst)
    except (json.JSONDecodeError, OSError):
        return {}


def zapisz_stan(stan: dict[str, Any], sciezka: str | os.PathLike) -> None:
    """Atomowy zapis stanu: tempfile + os.replace w tym samym katalogu."""
    p = Path(sciezka)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_nazwa = tempfile.mkstemp(
        prefix="stan-", suffix=".tmp", dir=str(p.parent)
    )
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(stan, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                # fsync bywa niedostepne (np. niektore wolumeny docker/windows) — pomijamy
                pass
        os.replace(tmp_nazwa, p)
    except Exception:
        try:
            os.unlink(tmp_nazwa)
        except OSError:
            pass
        raise


def flaga_reset(katalog_stanu: str | os.PathLike) -> Path:
    """Sciezka do pliku-sygnalu resetu. Utworzenie tego pliku z zewnatrz
    (np. przez workflow 06 demo/reset) powoduje bump numeru przebiegu."""
    return Path(katalog_stanu) / "reset.flag"

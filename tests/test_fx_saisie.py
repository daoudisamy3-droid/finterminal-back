"""D62-2 — le change d'une transaction datée est le fixing BCE de son jour.

À 11:00 à New York, le fixing BCE est à 0,105 % d'écart médian du marché
(90ᵉ centile 0,265 %) contre 0,461 % pour la barre Yahoo du jour
(`docs/phase0/change-historique.md`).
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest

from app.services.fx import FXService

AUJOURDHUI = date(2026, 11, 30)  # un lundi
FIXINGS = {"2026-11-25": 1.0910, "2026-11-26": 1.0920, "2026-11-27": 1.0930}


class _Cache:
    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


class _Ecb:
    def __init__(self, fixings: dict[str, float] | None) -> None:
        self.fixings = fixings
        self.appels: list[dict[str, Any]] = []

    async def get_eurusd_reference_rates(
        self, start: date, end: date, *, ttl: int | None = None
    ) -> dict[str, float] | None:
        self.appels.append({"start": start, "end": end, "ttl": ttl})
        if self.fixings is None:
            return None
        return {
            d: v for d, v in self.fixings.items()
            if start <= date.fromisoformat(d) <= end
        }


def _taux(
    monkeypatch: pytest.MonkeyPatch,
    jour: date,
    fixings: dict[str, float] | None = FIXINGS,
    releve: float | None = 1.1000,
) -> tuple[tuple[float, str] | None, _Ecb]:
    ecb = _Ecb(fixings)
    service = FXService(cache=_Cache(), ecb=ecb)

    async def _snapshot() -> dict[str, Any]:
        return {"rate": releve, "as_of": None}

    monkeypatch.setattr(service, "get_eurusd_snapshot", _snapshot)
    monkeypatch.setattr(service, "_today", lambda: AUJOURDHUI)
    return asyncio.run(service.get_eurusd_rate_at_date(jour)), ecb


def test_une_date_publiee_prend_son_fixing(monkeypatch) -> None:
    out, _ = _taux(monkeypatch, date(2026, 11, 26))

    assert out == (1.0920, "auto_bce")


def test_un_jour_passe_sans_fixing_prend_le_dernier_d_avant(monkeypatch) -> None:
    out, _ = _taux(monkeypatch, date(2026, 11, 29))  # dimanche

    assert out == (1.0930, "auto_bce")


def test_aujourd_hui_avant_publication_prend_le_cours_courant(monkeypatch) -> None:
    out, ecb = _taux(monkeypatch, AUJOURDHUI)

    assert out == (1.1000, "auto_cours")
    # Une fenêtre qui finit aujourd'hui est incomplète jusqu'à 16:00 CET : la
    # garder 24 h servirait le cours courant bien après la publication.
    assert ecb.appels[0]["ttl"] == 3600


def test_aujourd_hui_une_fois_publie_prend_le_fixing(monkeypatch) -> None:
    out, _ = _taux(monkeypatch, AUJOURDHUI, {**FIXINGS, "2026-11-30": 1.0940})

    assert out == (1.0940, "auto_bce")


def test_une_fenetre_passee_garde_la_duree_de_cache_par_defaut(monkeypatch) -> None:
    _, ecb = _taux(monkeypatch, date(2026, 11, 26))

    assert ecb.appels[0]["ttl"] is None


def test_une_bce_muette_ne_rend_aucun_taux(monkeypatch) -> None:
    # Jamais le cours courant à la place d'un fixing passé.
    out, _ = _taux(monkeypatch, date(2026, 11, 26), None)

    assert out is None


def test_aujourd_hui_sans_fixing_ni_cours_ne_rend_aucun_taux(monkeypatch) -> None:
    out, _ = _taux(monkeypatch, AUJOURDHUI, releve=None)

    assert out is None

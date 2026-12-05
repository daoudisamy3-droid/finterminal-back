"""D104 : une reponse Finnhub sans liste sous `ipoCalendar` n'est pas un
calendrier vide. Quatre formes de ce genre etaient servies au nom de Finnhub et
mises en cache (`scripts/measure_introductions_vides.py`)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.routes.markets import ipo_calendar


class Memoire:
    def __init__(self):
        self.ecrits = []

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        self.ecrits.append(value)


class Finnhub:
    def __init__(self, reponse):
        self.reponse = reponse

    async def get_ipo_calendar(self, from_date, to_date):
        return self.reponse


def _servir(reponse, *, client=True):
    cache = Memoire()
    state = SimpleNamespace(finnhub=Finnhub(reponse) if client else None, cache=cache)
    body = asyncio.run(ipo_calendar(SimpleNamespace(app=SimpleNamespace(state=state))))
    return body, cache.ecrits


@pytest.mark.parametrize(
    ("reponse", "cles"),
    [
        ({}, []),
        ({"ipoCalendar": None}, ["ipoCalendar"]),
        ({"error": "message"}, ["error"]),
        ([], None),
    ],
)
def test_forme_inattendue_nommee_et_jamais_cachee(reponse, cles):
    body, ecrits = _servir(reponse)
    assert body == {
        "source": "none",
        "data": [],
        "unavailable_reason": "unexpected_shape",
        "received_keys": cles,
    }
    assert ecrits == []


def test_liste_vide_de_finnhub_reste_une_reponse_de_finnhub():
    body, ecrits = _servir({"ipoCalendar": []})
    assert body == {"source": "finnhub", "data": [], "cached": False}
    assert ecrits == [[]]


def test_lignes_relayees_telles_quelles():
    lignes = [{"symbol": "XYZ", "date": "2026-12-09"}]
    body, ecrits = _servir({"ipoCalendar": lignes})
    assert body == {"source": "finnhub", "data": lignes, "cached": False}
    assert ecrits == [lignes]


def test_finnhub_muet_dit_pourquoi():
    body, ecrits = _servir(None)
    assert body == {"source": "none", "data": [], "unavailable_reason": "source_unavailable"}
    assert ecrits == []


def test_client_absent_dit_pourquoi():
    body, _ = _servir(None, client=False)
    assert body == {"source": "none", "data": [], "unavailable_reason": "client_missing"}

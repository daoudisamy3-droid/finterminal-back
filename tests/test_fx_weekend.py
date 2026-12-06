"""D119 — marché du change fermé, le portefeuille prend le dernier échange du vendredi.

Valeurs servies le dimanche 2026-12-06 : `.info` à 1,0818998 (19:12:08 UTC) quand
la dernière barre d'une heure du vendredi vaut 1,0830716
(`docs/phase0/change-portefeuille-weekend.md`).
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import pandas as pd
import pytest

from app.services import fx as fx_module
from app.services.fx import FXService
from tests.conftest import FakeCache

BARRES = {
    "2026-12-04 20:00+00:00": 1.0825,
    "2026-12-04 21:00+00:00": 1.0830716,
    "2026-12-04 22:00+00:00": 1.0829543,
}


def _epoch(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp())


@pytest.fixture
def source(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """`yf.Ticker` réglable : cotation `.info`, barres d'une heure, requêtes vues."""
    etat: dict[str, Any] = {"price": 1.0818998, "barres": BARRES, "appels": []}

    class _Ticker:
        def __init__(self, symbol: str, **kwargs: Any) -> None:
            self.symbol = symbol

        @property
        def info(self) -> dict[str, Any]:
            return {
                "regularMarketPrice": etat["price"],
                "regularMarketTime": _epoch(etat["time"]) if etat["time"] else None,
                "exchangeTimezoneName": "Europe/London",
                "quoteType": "CURRENCY",
            }

        def history(self, **kwargs: Any) -> pd.DataFrame:
            etat["appels"].append((self.symbol, kwargs))
            if etat["barres"] is None:
                raise RuntimeError("simulated failure")
            return pd.DataFrame(
                {"Close": list(etat["barres"].values())},
                index=pd.to_datetime(list(etat["barres"])),
            )

    monkeypatch.setattr(fx_module.yf, "Ticker", _Ticker)
    return etat


def _releve() -> dict[str, Any]:
    return asyncio.run(FXService(cache=FakeCache()).get_eurusd_snapshot())


@pytest.mark.parametrize(
    "instant",
    [
        "2026-12-04T22:00:00+00:00",
        "2026-12-05T14:00:00+00:00",
        "2026-12-06T19:12:08+00:00",
        "2026-12-06T21:59:59+00:00",
    ],
    ids=["vendredi-17h-new-york", "samedi", "dimanche", "dimanche-avant-reouverture"],
)
def test_marche_ferme_le_releve_est_le_dernier_echange_du_vendredi(source, instant) -> None:
    source["time"] = instant

    assert _releve() == {"rate": 1.0830716, "as_of": "2026-12-04T21:00:00+00:00"}


@pytest.mark.parametrize(
    "instant",
    ["2026-12-04T21:59:59+00:00", "2026-12-06T22:00:00+00:00", "2026-12-03T23:00:00+00:00"],
    ids=["vendredi-avant-17h", "dimanche-reouvert", "jeudi-soir"],
)
def test_marche_ouvert_le_releve_reste_le_spot_sans_requete_de_plus(source, instant) -> None:
    source["time"] = instant

    assert _releve() == {"rate": 1.0818998, "as_of": instant}
    assert source["appels"] == []


@pytest.mark.parametrize("barres", [None, {"2026-12-03 21:00+00:00": 1.08}], ids=["panne", "sans-vendredi"])
def test_sans_barre_du_vendredi_la_cotation_garde_sa_vraie_heure(source, barres) -> None:
    source["time"], source["barres"] = "2026-12-06T19:12:08+00:00", barres

    assert _releve() == {"rate": 1.0818998, "as_of": "2026-12-06T19:12:08+00:00"}


def test_une_cotation_sans_heure_n_est_pas_jugee(source) -> None:
    source["time"] = None

    assert _releve() == {"rate": 1.0818998, "as_of": None}
    assert source["appels"] == []


def test_l_equivalent_en_euro_suit_la_meme_regle(source) -> None:
    source["time"] = "2026-12-06T19:12:08+00:00"

    out = asyncio.run(FXService(cache=FakeCache()).get_eur_cross_quote("gbp"))

    assert out == {"price": 1.0830716, "time": _epoch("2026-12-04T21:00:00+00:00")}
    assert source["appels"] == [("EURGBP=X", {"period": "5d", "interval": "1h"})]

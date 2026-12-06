"""D62-1 — la série de change rend, pour le jour J, le taux de FIN de journée.

La « clôture » d'une barre quotidienne Yahoo sur une paire de change est son
ouverture : la fin du jour J est l'ouverture de la barre suivante, à 0,046 %
d'écart médian de la clôture de New York contre 0,199 %
(`docs/phase0/change-historique.md`).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pandas as pd
import pytest

from app.services import fx as fx_module
from app.services.fx import FXService

NAN = float("nan")


class _Cache:
    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


def _barres(lignes: dict[str, tuple[float, float]]) -> pd.DataFrame:
    """`{jour: (ouverture, cloture)}`, index à minuit Londres comme la source."""
    index = pd.DatetimeIndex(list(lignes), tz="Europe/London")
    return pd.DataFrame(
        {"Open": [o for o, _ in lignes.values()], "Close": [c for _, c in lignes.values()]},
        index=index,
    )


def _serie(
    monkeypatch: pytest.MonkeyPatch,
    barres: pd.DataFrame,
    releve: dict[str, Any],
) -> dict[str, float]:
    class _Ticker:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def history(self, **kwargs: Any) -> pd.DataFrame:
            return barres

    async def _snapshot() -> dict[str, Any]:
        return releve

    monkeypatch.setattr(fx_module.yf, "Ticker", _Ticker)
    service = FXService(cache=_Cache())
    monkeypatch.setattr(service, "get_eurusd_snapshot", _snapshot)
    return asyncio.run(service.get_eurusd_daily_series("1mo"))


# La « clôture » de chaque barre vaut son ouverture : c'est le défaut mesuré.
BARRES = {
    "2026-11-25": (1.0900, 1.0900),
    "2026-11-26": (1.0950, 1.0950),
    "2026-11-27": (1.0972, 1.0972),
}
RELEVE = {"rate": 1.0938525, "as_of": "2026-11-27T22:29:46+00:00"}


def test_le_jour_j_prend_l_ouverture_de_la_barre_suivante(monkeypatch) -> None:
    out = _serie(monkeypatch, _barres(BARRES), RELEVE)

    assert out == {
        "2026-11-25": 1.0950,
        "2026-11-26": 1.0972,
        "2026-11-27": 1.0938525,
    }


def test_un_releve_sans_heure_ne_date_pas_la_derniere_seance(monkeypatch) -> None:
    # Le repli du snapshot EST l'ouverture du jour : jamais lui.
    out = _serie(monkeypatch, _barres(BARRES), {"rate": 1.0972, "as_of": None})

    assert list(out) == ["2026-11-25", "2026-11-26"]


@pytest.mark.parametrize(
    "as_of",
    ["2026-11-26T22:00:00+00:00", "2026-11-30T09:00:00+00:00"],
    ids=["anterieur-a-la-seance", "trop-tardif"],
)
def test_un_releve_hors_de_la_seance_ne_la_date_pas(monkeypatch, as_of) -> None:
    out = _serie(monkeypatch, _barres(BARRES), {"rate": 1.2, "as_of": as_of})

    assert "2026-11-27" not in out


def test_la_reouverture_du_dimanche_date_encore_le_vendredi(monkeypatch) -> None:
    releve = {"rate": 1.0941, "as_of": "2026-11-29T22:15:00+00:00"}

    out = _serie(monkeypatch, _barres(BARRES), releve)

    assert out["2026-11-27"] == 1.0941


def test_une_barre_de_week_end_n_est_ni_une_seance_ni_la_fin_du_vendredi(monkeypatch) -> None:
    # D119, barres réelles du dimanche 2026-12-06 : Yahoo pose une barre provisoire
    # au 06/12, dont l'ouverture passait pour la fin du vendredi.
    barres = _barres(
        {
            "2026-12-03": (1.084258, 1.084410),
            "2026-12-04": (1.081291, 1.081315),
            "2026-12-06": (1.081666, 1.082368),
        }
    )
    releve = {"rate": 1.0830716, "as_of": "2026-12-04T21:00:00+00:00"}

    out = _serie(monkeypatch, barres, releve)

    assert out == {"2026-12-03": 1.081291, "2026-12-04": 1.0830716}


def test_une_ouverture_suivante_absente_laisse_un_trou(monkeypatch) -> None:
    barres = _barres({**BARRES, "2026-11-26": (NAN, 1.0950)})

    out = _serie(monkeypatch, barres, RELEVE)

    assert "2026-11-25" not in out
    assert out["2026-11-26"] == 1.0972


def test_une_source_muette_rend_une_serie_vide(monkeypatch) -> None:
    assert _serie(monkeypatch, pd.DataFrame(), RELEVE) == {}

"""R48-1 — profil de volatilité intrajournalier.

Le module est rejoué sur le GEL de la Phase 0 (`docs/phase0/volatilite-horaire-
brut.json`, dix cotations lues au MCP le 2026-11-17) : là où la Phase 0 et le
module voient les mêmes barres, ils doivent rendre les mêmes chiffres, au
quatrième chiffre du pourcentage. Là où le module écarte la première séance
coupée par la fenêtre (règle ajoutée par la Phase 0 §5.3), l'écart est borné.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from app.services import intraday_volatility as iv

ROOT = Path(__file__).resolve().parents[1]
FROZEN = json.loads(
    (ROOT / "docs" / "phase0" / "volatilite-horaire-brut.json").read_text(encoding="utf-8")
)
MEASURED = json.loads(
    (ROOT / "docs" / "phase0" / "volatilite-horaire.json").read_text(encoding="utf-8")
)["per_symbol"]

#: Cotations dont la fenêtre de 5 mois s'ouvrait EN SÉANCE (Phase 0 §5.3).
CUT_BY_WINDOW = {"MPWR", "AAPL", "EOG", "CRWD", "NVO", "TMDX", "BHP.AX"}


def _rows(symbol: str) -> list[dict]:
    return [
        {"Datetime": ts, "Open": o, "Close": c}
        for ts, o, c in FROZEN["reads"][symbol]["rows"]
    ]


def _profile(symbol: str) -> dict:
    partial = FROZEN["reads"][symbol]["partial_candles"] or {}
    return iv.intraday_volatility_profile(
        _rows(symbol), last_in_progress=partial.get("last") is not None
    )


@pytest.mark.parametrize("symbol", sorted(FROZEN["reads"]))
def test_le_module_rejoue_la_phase_0(symbol: str):
    got = _profile(symbol)
    measured = MEASURED[symbol]
    buckets = {b["start"]: b for b in got["buckets"]}
    assert sorted(buckets) == sorted(measured["profile_A_pct"])
    assert got["excluded"]["in_progress_bar"] == measured["dropped_partial"]
    cut = got["excluded"]["incomplete_first_session"]
    if symbol in CUT_BY_WINDOW:
        assert cut is not None and cut["first_bucket"] != got["opening_bucket"]
        assert got["window"]["sessions"] == measured["sessions"] - 1
        for start, b in buckets.items():
            # La séance coupée ne retire qu'une poignée de barres par case.
            assert measured["profile_n"][start] - b["n"] in (0, 1)
            assert b["mean_abs_return_pct"] == pytest.approx(
                measured["profile_A_pct"][start], rel=0.05
            )
    else:
        assert cut is None
        assert got["window"]["sessions"] == measured["sessions"]
        for start, b in buckets.items():
            assert b["n"] == measured["profile_n"][start]
            assert b["mean_abs_return_pct"] == pytest.approx(
                measured["profile_A_pct"][start], abs=1e-4
            )


def test_la_case_d_ouverture_est_la_plus_agitee_sur_le_panel():
    """Phase 0 §5.2 : 10 sur 10, et le module la nomme `is_opening`."""
    for symbol in FROZEN["reads"]:
        got = _profile(symbol)
        top = max(got["buckets"], key=lambda b: b["mean_abs_return_pct"])
        assert top["is_opening"], symbol


def test_la_derniere_case_de_new_york_est_nommee():
    got = _profile("EOG")
    assert got["opening_bucket"] == "09:30"
    assert got["session_last_bucket"] == "15:30"
    last = [b for b in got["buckets"] if b["is_session_last"]]
    assert [b["start"] for b in last] == ["15:30"]


def test_aucune_moyenne_signee_n_est_servie():
    text = json.dumps(_profile("AAPL"))
    for forbidden in ("signed", "mean_return", "direction_pct", "best"):
        assert forbidden not in text


def test_le_bloc_reste_petit_sur_le_panel():
    """C5 de la Phase 0 : bloc ≤ 2 048 octets ; le bloc servi porte en plus
    ses textes, borné ici à 4 Ko au pire du panel."""
    sizes = [
        len(json.dumps(_profile(s), ensure_ascii=False, separators=(",", ":")).encode())
        for s in FROZEN["reads"]
    ]
    assert max(sizes) <= 4096


# --- cas synthétiques -------------------------------------------------------


def _session(day: str, offset: str, closes: list[float], start_hour: int = 9) -> list[dict]:
    rows = []
    prev = closes[0]
    for i, c in enumerate(closes):
        rows.append(
            {
                "Datetime": f"{day}T{start_hour + i:02d}:00:00{offset}",
                "Open": prev,
                "Close": c,
            }
        )
        prev = c
    return rows


def test_le_saut_de_nuit_n_entre_dans_aucune_case():
    rows = _session("2026-01-05", "+01:00", [100, 101, 102])
    # Ouverture du lendemain à 110 : un saut de ln(110/102), puis une barre
    # d'ouverture plate.
    rows += [
        {"Datetime": "2026-01-06T09:00:00+01:00", "Open": 110, "Close": 110},
        {"Datetime": "2026-01-06T10:00:00+01:00", "Open": 110, "Close": 110},
        {"Datetime": "2026-01-06T11:00:00+01:00", "Open": 110, "Close": 110},
    ]
    got = iv.intraday_volatility_profile(rows, last_in_progress=False)
    assert got["overnight_gap"]["n"] == 1
    assert got["overnight_gap"]["mean_abs_return_pct"] == pytest.approx(
        round(100 * abs(math.log(110 / 102)), 4)
    )
    # Sous 40 observations, chaque case est retirée et nommée.
    assert got["buckets"] == []
    assert {b["start"] for b in got["buckets_dropped"]} == {"09:00", "10:00", "11:00"}
    assert all(b["reason"] == "below_min_observations" for b in got["buckets_dropped"])


def test_une_case_a_40_observations_est_gardee_a_39_retiree():
    rows = []
    for d in range(40):
        day = f"2026-02-{1 + d % 28:02d}" if d < 28 else f"2026-03-{d - 27:02d}"
        closes = [100, 101] if d < 39 else [100]
        rows += _session(day, "+01:00", closes)
    got = iv.intraday_volatility_profile(rows, last_in_progress=False)
    kept = {b["start"]: b["n"] for b in got["buckets"]}
    dropped = {b["start"]: b["n"] for b in got["buckets_dropped"]}
    assert kept == {"09:00": 40}
    assert dropped == {"10:00": 39}


def test_le_changement_d_heure_ne_deplace_pas_la_case():
    """Même heure LOCALE de part et d'autre du 2026-10-25 (Europe) : une case."""
    rows = _session("2026-10-23", "+02:00", [100, 101])
    rows += _session("2026-10-26", "+01:00", [101, 102])
    got = iv.intraday_volatility_profile(rows, last_in_progress=False)
    starts = {b["start"] for b in got["buckets_dropped"]}
    assert starts == {"09:00", "10:00"}


def test_la_barre_en_cours_est_ecartee_et_comptee():
    rows = _session("2026-01-05", "+01:00", [100, 101, 150])
    got = iv.intraday_volatility_profile(rows, last_in_progress=True)
    assert got["excluded"]["in_progress_bar"] == 1
    assert {b["start"] for b in got["buckets_dropped"]} == {"09:00", "10:00"}


def test_un_prix_absent_prive_aussi_la_barre_suivante_de_rendement():
    rows = _session("2026-01-05", "+01:00", [100, 101, 102, 103])
    rows[1]["Close"] = None
    got = iv.intraday_volatility_profile(rows, last_in_progress=False)
    # 10:00 (prix absent) et 11:00 (plus de clôture voisine) : sans rendement.
    assert got["excluded"]["bars_without_return"] == 2
    assert {b["start"]: b["n"] for b in got["buckets_dropped"]} == {"09:00": 1, "12:00": 1}


def test_une_ligne_sans_decalage_n_entre_dans_aucune_case():
    rows = [{"Datetime": "2026-01-05T09:00:00", "Open": 100, "Close": 101}]
    got = iv.intraday_volatility_profile(rows, last_in_progress=False)
    assert got["excluded"]["unreadable_timestamp_bars"] == 1
    assert got["window"]["sessions"] == 0
    assert got["opening_bucket"] is None


def test_une_serie_vide_rend_un_bloc_vide_et_nomme():
    got = iv.intraday_volatility_profile([], last_in_progress=False)
    assert got["buckets"] == [] and got["window"]["sessions"] == 0
    assert got["overnight_gap"]["mean_abs_return_pct"] is None


# --- la route ---------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import (
        OutOfCoverageError,
        SourceUnavailableError,
        TickerNotFoundError,
    )
    from app.main import out_of_coverage_handler
    from app.routes import ticker as routes

    state: dict = {"rows": _rows("RIO.L")}

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d"):
            state["asked"] = (symbol, period, interval)
            if symbol == "NOPE":
                raise TickerNotFoundError(symbol)
            if symbol == "DOWN":
                raise SourceUnavailableError("yfinance", "panne")
            if symbol == "THIN":
                return _session("2026-01-05", "+01:00", [100, 101, 102])
            return state["rows"]

    app = FastAPI()
    app.include_router(routes.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = _YF()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_la_route_lit_cinq_mois_horaires_et_sert_le_bloc(client):
    body = client.get("/api/v1/ticker/rio.l/intraday-volatility").json()
    assert client.state["asked"] == ("RIO.L", "5mo", "1h")
    assert body["source"] == "yfinance" and body["symbol"] == "RIO.L"
    assert body["family"] == "intraday_volatility"
    assert body["data"]["opening_bucket"] == "08:00"
    # La barre de 16:00 du 17/11 est close depuis longtemps à l'horloge du
    # test : `partial_candles` ne la nomme pas, comme au gel.
    assert body["data"] == _profile("RIO.L")


def test_la_route_refuse_sans_case_servable(client):
    r = client.get("/api/v1/ticker/THIN/intraday-volatility")
    assert r.status_code == 404 and r.json()["error"] == "out_of_coverage"
    assert "40 observations" in r.json()["detail"]


def test_la_route_rend_404_et_503(client):
    assert client.get("/api/v1/ticker/NOPE/intraday-volatility").status_code == 404
    assert client.get("/api/v1/ticker/DOWN/intraday-volatility").status_code == 503

"""R79 : la vue détaillée d'un secteur, rejouée sur le gel de sa Phase 0.

Mesures : `docs/phase0/detail-secteur.md`. Le gel porte la dernière clôture
ajustée de chaque mois entier ; la sonde calcule sans importer l'application,
et le module doit rendre les mêmes rendements, aux mêmes mois.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.services import sector_detail as D
from app.services import sector_performance
from scripts import measure_detail_secteur as m

GEL = json.loads(m.FROZEN.read_text(encoding="utf-8"))["etfs"]


def _bars(symbol: str) -> list[dict[str, Any]]:
    """Les fins de mois gelées, puis une séance de décembre 2026 : novembre est entier."""
    ends = GEL[symbol]["month_ends"]
    rows = ends + [["2026-12-11", ends[-1][1] * 1.02]]
    return [{"Date": d + "T00:00:00-05:00", "Close": c} for d, c in rows]


def _build(symbol: str = "XLK", bars: list[dict[str, Any]] | None = None, **kw: Any):
    return D.build(symbol, _bars(symbol) if bars is None else bars, kw.get("partial_last"),
                   "source_adj_close")


def _walk(start: date, closes: list[float]) -> list[dict[str, Any]]:
    """Une séance par jour calendaire : de quoi fabriquer des mois à la main."""
    return [{"Date": (start + timedelta(days=i)).isoformat(), "Close": c}
            for i, c in enumerate(closes)]


def test_the_panel_is_the_phase0_one() -> None:
    assert tuple(sector_performance.PANEL) == m.ETFS


@pytest.mark.parametrize("symbol", m.ETFS)
def test_the_monthly_returns_are_the_phase0_ones(symbol: str) -> None:
    expected = [[k, round(v, 4)] for k, v in m.monthly_returns(GEL[symbol]["month_ends"])]
    block = _build(symbol)["monthly_returns"]
    assert block["points"] == expected
    assert block["first"] == expected[0][0] and block["n"] == len(expected)


def test_every_series_says_its_start_its_source_and_its_frequency() -> None:
    data = _build()
    series = [data["level"], data["monthly_returns"], data["drawdown"]["underwater"],
              *data["rolling_returns"].values()]
    assert len(series) == 7
    for s in series:
        # `annual_last` est arrivé avec R89-1b : quatre horizons glissants au
        # mois pesaient 52 % de la réponse. Cette assertion a échoué au
        # passage, et elle a bien fait son travail — une fréquence neuve ne
        # doit pas entrer sans que personne la voie.
        assert s["source"] == "yfinance"
        assert s["frequency"] in ("monthly", "weekly", "annual_last")
        assert s["first"] == s["points"][0][0] and s["last"] == s["points"][-1][0]


def test_the_listing_month_and_the_running_month_give_no_return() -> None:
    # Coté le 20/01, dernière séance le 10/03 : seul février est un mois entier.
    data = _build(bars=_walk(date(2020, 1, 20), [100.0] * 12 + [110.0] * 29 + [200.0] * 10))
    assert data["monthly_returns"]["points"] == [["2020-02", 10.0]]
    assert data["first_session"] == "2020-01-20" and data["as_of"] == "2020-03-10"
    assert data["running_month"]["month"] == "2020-03"
    assert data["running_month"]["return_pct"] == round((200 / 110 - 1) * 100, 4)


def test_a_session_in_progress_is_dropped_but_still_closes_the_month_before() -> None:
    bars = _walk(date(2020, 1, 1), [100.0] * 31 + [120.0] * 29 + [500.0])
    data = _build(bars=bars, partial_last="2020-03-01")
    assert data["as_of"] == "2020-02-29" and data["excluded_partial"] == "2020-03-01"
    assert data["monthly_returns"]["points"] == [["2020-02", 20.0]]
    assert data["level"]["latest"]["level"] == 120.0  # jamais 500
    assert data["running_month"] is None


def test_a_missing_month_is_a_hole_never_a_two_month_return() -> None:
    bars = [b for b in _bars("XLK") if not b["Date"].startswith("2010-05")]
    data = _build(bars=bars)
    months = [p[0] for p in data["monthly_returns"]["points"]]
    assert "2010-05" not in months and "2010-06" not in months
    assert data["monthly_returns"]["missing_months"] == ["2010-05", "2010-06"]


def test_a_rolling_return_is_annualised_between_two_month_ends() -> None:
    ends = {d[:7]: c for d, c in GEL["XLK"]["month_ends"]}
    block = _build()["rolling_returns"]["3y"]
    points = dict(map(tuple, block["points"]))
    assert block["first"] == "2001-12"
    assert points["2026-11"] == round(((ends["2026-11"] / ends["2023-11"]) ** (1 / 3) - 1) * 100, 4)
    assert block["latest"] == {"month": "2026-11", "value_pct": points["2026-11"]}

    # **CES DEUX ASSERTIONS DISAIENT L'INVERSE, ET C'EST TOUT L'OBJET DE
    # R89-1b.** Elles comparaient `min` et `negative` aux POINTS SERVIS ; depuis
    # que la série est échantillonnée à l'année, les points servis sont 19 des
    # 216 mois calculés, et ce test ne passerait que si les statistiques avaient
    # été recalculées sur eux. Mesuré au moment de la bascule : le pire
    # rendement glissant à 3 ans vaut **−38,1365 % sur tous les mois** contre
    # **−34,9349 % sur les seuls décembres** — un écart de 3,2 points sur le
    # chiffre le plus lu du bloc.
    tous = {
        m: round(((ends[m] / ends[f"{int(m[:4]) - 3}{m[4:]}"]) ** (1 / 3) - 1) * 100, 4)
        for m in ends
        if f"{int(m[:4]) - 3}{m[4:]}" in ends
    }
    assert block["months_computed"] == len(tous) > len(points), (
        "les statistiques portent sur plus de mois que la série n'en sert"
    )
    assert block["min"]["value_pct"] == min(tous.values())
    assert block["min"]["value_pct"] != min(points.values()), (
        "si les deux coïncidaient, ce test ne prouverait rien sur ce jeu"
    )
    assert block["negative"] == sum(v < 0 for v in tous.values())
    assert block["negative"] != sum(v < 0 for v in points.values())


def test_a_horizon_longer_than_the_history_is_empty_and_named() -> None:
    block = _build("XLC")["rolling_returns"]["10y"]
    assert block["points"] == [] and block["first"] is None and block["latest"] is None
    assert block["unavailable_reason"] == "insufficient_history"


def test_the_drawdown_reads_the_sessions_not_the_month_ends() -> None:
    # Le creux tombe en milieu de mois : une lecture en fin de mois le raterait.
    bars = _walk(date(2020, 1, 1), [100.0] * 40 + [40.0] + [100.0] * 30)
    drawdown = _build(bars=bars)["drawdown"]
    assert drawdown["max_drawdown_pct"] == -60.0
    assert drawdown["trough_date"] == "2020-02-10"
    assert min(p[1] for p in drawdown["underwater"]["points"]) == -60.0


def test_seasonality_counts_each_month_and_says_what_it_is_worth() -> None:
    data = _build("XLC")
    rows = data["seasonality"]["months"]
    assert [r["month"] for r in rows] == list(range(1, 13))
    assert sum(r["n"] for r in rows) == data["monthly_returns"]["n"]
    july = [v for k, v in m.monthly_returns(GEL["XLC"]["month_ends"]) if k.endswith("-07")]
    assert rows[6]["n"] == len(july) == 9
    assert rows[6]["mean_pct"] == round(sum(july) / len(july), 4)
    assert "hasard" in data["seasonality"]["note"]


def test_a_calendar_month_never_seen_is_null_not_zero() -> None:
    data = _build(bars=_walk(date(2020, 1, 20), [100.0] * 12 + [110.0] * 29 + [200.0] * 10))
    december = data["seasonality"]["months"][11]
    assert december["n"] == 0 and december["mean_pct"] is None


def test_the_distribution_holds_and_the_refused_moments_stay_out() -> None:
    data = _build()
    values = [v for _, v in m.monthly_returns(GEL["XLK"]["month_ends"])]
    block = data["distribution"]
    assert block["n"] == 335 and block["negative"] == sum(v < 0 for v in values)
    assert block["max"]["value_pct"] == round(max(values), 4)
    assert block["q1_pct"] <= block["median_pct"] <= block["q3_pct"]
    # C3 : l'aplatissement ne tient pas son critère sur XLE.
    assert not {"skewness", "kurtosis", "excess_kurtosis"} & set(block)


def test_an_unadjusted_close_withholds_the_return_label() -> None:
    data = D.build("XLK", _bars("XLK"), None, "raw_close")
    assert data["basis"] is None
    assert data["basis_unavailable_reason"] == "close_basis_not_adjusted:raw_close"


def test_no_judgement_word_enters_the_payload() -> None:
    text = json.dumps(_build(), ensure_ascii=False).lower()
    for word in ("surperform", "attractif", "cher", "surpond", "opportunit", "favorable"):
        assert word not in text


# --- La route -----------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import SourceUnavailableError
    from app.routes import discovery as routes

    state: dict[str, Any] = {"asked": [], "down": False}

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d"):
            state["asked"].append((symbol, period, interval))
            if state["down"]:
                raise SourceUnavailableError("yfinance", "panne simulee")
            return _bars(symbol)

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_the_route_reads_the_whole_daily_series_once(client) -> None:
    body = client.get("/api/v1/markets/sector-performance/xlk").json()
    assert client.state["asked"] == [("XLK", "max", "1d")]
    assert body["source"] == "yfinance"
    assert body["adjustment_rule"]["default"] == "source_adj_close"
    assert body["data"]["symbol"] == "XLK" and body["data"]["basis"]


def test_an_etf_outside_the_panel_is_refused_before_any_read(client) -> None:
    response = client.get("/api/v1/markets/sector-performance/SPY")
    assert response.status_code == 422
    assert response.json()["detail"]["valid_symbols"] == list(sector_performance.PANEL)
    assert client.state["asked"] == []


def test_the_route_names_a_silent_source(client) -> None:
    client.state["down"] = True
    body = client.get("/api/v1/markets/sector-performance/XLE").json()
    assert body["source"] == "none" and body["data"] is None
    assert body["unavailable_reason"] == "yfinance_unreachable"

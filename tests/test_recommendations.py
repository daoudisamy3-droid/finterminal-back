"""Famille `recommendations` : un comptage d'avis, séparé des estimations.

Le défaut corrigé, mesuré en prod sur le MÊME endpoint :

    /ticker/AAPL/analyst-estimates  source=fmp
      10 lignes prévisionnelles {date, revenueAvg, epsAvg, ebitdaAvg, …}

    /ticker/EOG/analyst-estimates   source=yfinance
      4 lignes de sondage {period, strongBuy, buy, hold, sell, strongSell}

Ce ne sont pas deux formats d'une même donnée. Ce sont deux données
différentes servies sous un même nom de famille, et aucun normalizer ne
peut les réconcilier sans en fabriquer une — traduire un vote en chiffre
d'affaires prévisionnel reviendrait à l'inventer. D'où la séparation.

À ne pas confondre avec `price_target`, où les deux sources répondent bien à
la même question : là, un normalizer est légitime (cf. test_price_target.py).

Fixtures RÉELLES (cf. `_meta`) : la sortie exacte de
`YFinanceService.get_recommendations` (clé `index` parasite comprise) et le
payload FMP `grades-consensus` capturé en prod.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.exceptions import DataIncompleteError, SourceUnavailableError, TickerNotFoundError
from app.routing import get_data_sources
from app.services import normalize

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quote"


def _fixture(name: str) -> object:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["payload"]


def _make_client(fmp: object, yfsvc: object) -> "TestClient":
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = fmp
    app.state.edgar = None
    app.state.yfinance = yfsvc
    app.state.twelvedata = None
    return TestClient(app)


# --- Le normalizer yfinance --------------------------------------------------


def test_the_four_native_periods_are_kept_because_they_are_data():
    """0m / -1m / -2m / -3m : voir la révision d'un consensus EST l'information.

    C'est ce qui distingue cette famille d'un instantané. Tronquer à la
    période courante jetterait la seule chose qui bouge.
    """
    rows = normalize.yfinance_recommendations_to_contract(
        _fixture("recommendations_yfinance_AAPL")
    )

    assert [row["period"] for row in rows] == ["0m", "-1m", "-2m", "-3m"]
    assert rows[0] == {
        "period": "0m", "strongBuy": 6, "buy": 21, "hold": 13, "sell": 3, "strongSell": 2
    }
    assert rows[3]["strongBuy"] == 7


def test_the_index_key_is_stripped_because_it_carries_nothing():
    """`_df_to_records` ajoute `index` (0,1,2,3) depuis le RangeIndex.

    Elle répète la position dans la liste et n'a rien à faire dans une
    réponse d'API. Mesuré : elle était bien servie avant ce correctif.
    """
    raw = _fixture("recommendations_yfinance_AAPL")
    assert all("index" in row for row in raw), "la fixture doit porter le défaut"

    rows = normalize.yfinance_recommendations_to_contract(raw)

    assert all(set(row) == set(normalize._RECOMMENDATIONS_KEYS) for row in rows)
    assert all("index" not in row for row in rows)


def test_a_zero_count_is_a_measurement_and_survives():
    """`null ≠ 0`. EOG a exactement zéro analyste à « vendre », sur 4 périodes.

    Confondre ce zéro avec une absence ferait passer une mesure pour un trou.
    """
    rows = normalize.yfinance_recommendations_to_contract(
        _fixture("recommendations_yfinance_EOG")
    )

    assert all(row["sell"] == 0 for row in rows)
    assert all(row["strongSell"] == 0 for row in rows)
    assert all(row["sell"] is not None for row in rows)


def test_an_unreadable_count_becomes_null_not_zero():
    """L'autre moitié de `null ≠ 0` : illisible n'est pas nul."""
    rows = normalize.yfinance_recommendations_to_contract(
        [{"period": "0m", "strongBuy": "trois", "buy": None, "hold": 2, "sell": True, "strongSell": "0"}]
    )

    assert rows[0]["strongBuy"] is None
    assert rows[0]["buy"] is None
    assert rows[0]["hold"] == 2
    assert rows[0]["sell"] is None      # un booléen n'est pas un comptage
    assert rows[0]["strongSell"] == 0   # une chaîne numérique, si


@pytest.mark.parametrize(
    "records", [None, [], {}, "", 0, [None], ["bruit"], [{"strongBuy": 3}]],
    ids=["none", "vide", "dict", "chaine", "zero", "ligne-none", "ligne-texte", "sans-periode"],
)
def test_junk_and_periodless_rows_are_dropped(records):
    """Sans `period`, un comptage ne se rattache à rien."""
    assert normalize.yfinance_recommendations_to_contract(records) == []


# --- Le normalizer FMP -------------------------------------------------------


def test_the_fmp_single_row_is_labelled_as_the_current_period():
    """FMP ne publie ni date ni période. `0m` = le consensus courant."""
    rows = normalize.fmp_grades_to_recommendations(_fixture("grades_fmp_AAPL"))

    assert len(rows) == 1
    assert rows[0]["period"] == "0m"
    assert rows[0]["strongBuy"] == 1
    assert rows[0]["buy"] == 69
    assert rows[0]["hold"] == 32
    assert rows[0]["sell"] == 9
    assert rows[0]["strongSell"] == 0


def test_the_fmp_depth_is_never_padded_to_match_yfinance():
    """1 période contre 4, et l'écart reste visible.

    Recopier `0m` sur `-1m`/`-2m`/`-3m` fabriquerait une stabilité que FMP
    n'a jamais mesurée — un consensus figé sur trois mois se lirait comme une
    absence de révision.
    """
    from_fmp = normalize.fmp_grades_to_recommendations(_fixture("grades_fmp_AAPL"))
    from_yf = normalize.yfinance_recommendations_to_contract(
        _fixture("recommendations_yfinance_AAPL")
    )

    assert len(from_fmp) == 1
    assert len(from_yf) == 4
    assert [row["period"] for row in from_fmp] == ["0m"]


def test_the_fmp_consensus_label_is_relayed_never_computed():
    """`consensus` est le libellé publié PAR FMP, additif. yfinance n'en a pas."""
    fmp_row = normalize.fmp_grades_to_recommendations(_fixture("grades_fmp_AAPL"))[0]
    yf_row = normalize.yfinance_recommendations_to_contract(
        _fixture("recommendations_yfinance_AAPL")
    )[0]

    assert fmp_row["consensus"] == "Buy"
    assert set(fmp_row) - set(yf_row) == set(normalize._RECOMMENDATIONS_EXTRA_KEYS)
    assert set(yf_row) - set(fmp_row) == set()


def test_the_fmp_empty_coverage_gives_an_empty_list():
    """Mesuré : EOG et RIO rendent `[]` chez FMP. C'est pour ça que yfinance est primaire."""
    assert _fixture("grades_fmp_EOG") == []
    assert normalize.fmp_grades_to_recommendations(_fixture("grades_fmp_EOG")) == []


def test_a_row_with_no_readable_count_at_all_is_dropped():
    """Une ligne dont les cinq comptages sont illisibles n'est pas un consensus."""
    assert normalize.fmp_grades_to_recommendations(
        [{"symbol": "X", "consensus": "Buy"}]
    ) == []


# --- Le plan de routing ------------------------------------------------------


def test_yfinance_leads_the_recommendations_plan_and_that_is_measured():
    """Ordre inverse de l'habitude, et justifié : couverture et profondeur.

    yfinance couvre AAPL, EOG et RIO avec 4 périodes ; FMP ne couvre qu'AAPL
    avec 1 période.
    """
    assert get_data_sources("AAPL")["recommendations"] == ["yfinance", "fmp"]
    assert get_data_sources("AIXA.DE")["recommendations"] == ["yfinance"]


def test_analyst_estimates_routes_to_fmp_then_to_yfinance_forecasts():
    """yfinance est revenu dans le plan — mais pour ses PRÉVISIONS, pas ses avis.

    Chantier analysts-yfinance (2026-09-16) : `earnings_estimate` et
    `revenue_estimate` sont la même donnée que FMP. Le comptage d'avis, lui,
    ne revient pas : `test_estimates_never_serve_the_opinion_count` garde la
    porte.
    """
    assert get_data_sources("AAPL")["analyst_estimates"] == ["fmp", "yfinance"]
    assert get_data_sources("AIXA.DE")["analyst_estimates"] == ["yfinance"]


# --- Bout en bout ------------------------------------------------------------


class _YF:
    def __init__(self, payload, estimates=None) -> None:
        self.payload = payload
        self.calls: list[str] = []
        # Payload brut `get_analyst_estimates`. `{}` = la source ne sert rien.
        self.estimates = {} if estimates is None else estimates
        self.estimate_calls: list[str] = []

    async def get_analyst_estimates(self, symbol: str):
        self.estimate_calls.append(symbol)
        if isinstance(self.estimates, Exception):
            raise self.estimates
        return self.estimates

    async def get_recommendations(self, symbol: str):
        self.calls.append(symbol)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class _FMP:
    def __init__(self, grades=None, estimates=None) -> None:
        self.grades = grades
        self.estimates = estimates
        self.estimate_calls: list[str] = []

    async def get_grades_consensus(self, symbol: str):
        if isinstance(self.grades, Exception):
            raise self.grades
        return self.grades

    async def get_analyst_estimates(self, symbol: str):
        self.estimate_calls.append(symbol)
        if isinstance(self.estimates, Exception):
            raise self.estimates
        return self.estimates


def test_the_route_serves_yfinance_with_its_four_periods():
    yf = _YF(_fixture("recommendations_yfinance_EOG"))
    body = _make_client(_FMP(), yf).get("/api/v1/ticker/EOG/recommendations").json()

    assert body["source"] == "yfinance"
    assert body["family"] == "recommendations"
    assert body["symbol"] == "EOG"
    assert len(body["data"]) == 4
    assert [row["period"] for row in body["data"]] == ["0m", "-1m", "-2m", "-3m"]
    assert yf.calls == ["EOG"]


def test_the_route_falls_back_to_fmp_with_a_single_period():
    """yfinance vide -> FMP prend la main, même contrat, profondeur moindre."""
    body = _make_client(
        _FMP(grades=_fixture("grades_fmp_AAPL")), _YF([])
    ).get("/api/v1/ticker/AAPL/recommendations").json()

    assert body["source"] == "fmp"
    assert len(body["data"]) == 1
    assert body["data"][0]["period"] == "0m"
    assert body["data"][0]["consensus"] == "Buy"


def test_no_source_covers_the_ticker_gives_200_and_an_empty_list():
    """Pas de couverture analyste = un fait, pas une panne. Jamais 503."""
    response = _make_client(_FMP(grades=[]), _YF([])).get(
        "/api/v1/ticker/EOG/recommendations"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "none"
    assert body["data"] == []


def test_both_sources_expose_the_same_six_contract_keys():
    """L'invariant d'enveloppe : le front ne doit pas renifler la source."""
    from_yf = _make_client(_FMP(), _YF(_fixture("recommendations_yfinance_AAPL"))).get(
        "/api/v1/ticker/AAPL/recommendations"
    ).json()["data"][0]
    from_fmp = _make_client(_FMP(grades=_fixture("grades_fmp_AAPL")), _YF([])).get(
        "/api/v1/ticker/AAPL/recommendations"
    ).json()["data"][0]

    for key in normalize._RECOMMENDATIONS_KEYS:
        assert key in from_yf, key
        assert key in from_fmp, key


# --- /analyst-estimates : FMP puis les PRÉVISIONS yfinance -------------------


@pytest.fixture(autouse=True)
def _fixtures_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le jour de capture des fixtures `analysts/` : la garde des 400 jours en dépend."""
    from datetime import date

    from app.services import analysts

    monkeypatch.setattr(analysts, "today_utc", lambda: date(2026, 9, 16))


def _yf_estimates_fixture(name: str) -> dict:
    path = Path(__file__).resolve().parent / "fixtures" / "analysts" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))["payload"]


def test_estimates_never_serve_the_opinion_count():
    """Le test qui compte : la famille ne doit plus JAMAIS servir un comptage.

    Il n'assert pas une valeur mais la PORTE — le chemin yfinance de
    `/analyst-estimates` n'appelle jamais `get_recommendations`, et ce qu'il
    sert porte les clés FMP de prévision, aucune clé de comptage.
    """
    yf = _YF(
        _fixture("recommendations_yfinance_EOG"),
        estimates=_yf_estimates_fixture("estimates_eog"),
    )
    body = _make_client(_FMP(estimates=DataIncompleteError()), yf).get(
        "/api/v1/ticker/EOG/analyst-estimates"
    ).json()

    assert yf.calls == []
    assert yf.estimate_calls == ["EOG"]
    assert body["source"] == "yfinance"
    for row in body["data"]:
        assert "epsAvg" in row
        assert not set(row) & {"strongBuy", "buy", "hold", "sell", "strongSell", "period"}


def test_no_coverage_anywhere_answers_404_data_unavailable_and_names_the_alternative():
    """404 et pas 200 + [] : « pas de couverture » n'est pas « couverture vide ».

    Le corps porte l'étiquette machine `data_unavailable`, la même que
    `/peers` sur un symbole hors univers, et pointe vers /recommendations.
    Il nomme les sources essayées.
    """
    yf = _YF([])
    response = _make_client(_FMP(estimates=DataIncompleteError()), yf).get(
        "/api/v1/ticker/EOG/analyst-estimates"
    )

    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "data_unavailable"
    assert body["symbol"] == "EOG"
    assert "/recommendations" in body["detail"]
    assert "fmp, yfinance" in body["detail"]
    assert yf.estimate_calls == ["EOG"]


def test_a_non_us_ticker_never_calls_fmp_and_is_served_by_yfinance():
    """Plan `[yfinance]` hors US : pas d'appel FMP inutile, et AIXA.DE est servie."""
    fmp = _FMP(estimates=DataIncompleteError())
    yf = _YF([], estimates=_yf_estimates_fixture("estimates_aixa_de"))
    response = _make_client(fmp, yf).get("/api/v1/ticker/AIXA.DE/analyst-estimates")

    assert response.status_code == 200
    assert response.json()["source"] == "yfinance"
    assert fmp.estimate_calls == []
    assert yf.estimate_calls == ["AIXA.DE"]


def test_a_non_us_ticker_without_estimates_is_a_404():
    fmp = _FMP(estimates=DataIncompleteError())
    response = _make_client(fmp, _YF([])).get("/api/v1/ticker/AIXA.DE/analyst-estimates")

    assert response.status_code == 404
    assert response.json()["error"] == "data_unavailable"
    assert fmp.estimate_calls == []


def test_a_real_fmp_outage_stays_a_503_and_never_becomes_a_404():
    """La distinction qui compte le plus de ce fichier.

    « Aucune source ne couvre ce titre » et « une source est en panne » ne
    peuvent pas partager un code. Annoncer une absence définitive pendant une
    coupure passagère est exactement l'erreur que la gate `out_of_coverage`
    évite dans l'autre sens.
    """
    response = _make_client(
        _FMP(estimates=SourceUnavailableError("fmp", "HTTP 503")), _YF([])
    ).get("/api/v1/ticker/AAPL/analyst-estimates")

    assert response.status_code == 503
    assert "error" not in response.json()


def test_an_fmp_outage_is_rescued_by_yfinance_forecasts():
    """La panne ne devient 503 que si PERSONNE ne répond."""
    body = _make_client(
        _FMP(estimates=SourceUnavailableError("fmp", "HTTP 402")),
        _YF([], estimates=_yf_estimates_fixture("estimates_aapl")),
    ).get("/api/v1/ticker/AAPL/analyst-estimates").json()

    assert body["source"] == "yfinance"
    assert [row["periodLabel"] for row in body["data"]] == ["+1y", "0y"]


def test_a_yfinance_outage_is_a_503_too():
    response = _make_client(
        _FMP(estimates=DataIncompleteError()),
        _YF([], estimates=SourceUnavailableError("yfinance", "HTTP 500")),
    ).get("/api/v1/ticker/AAPL/analyst-estimates")

    assert response.status_code == 503


def test_an_unknown_ticker_is_a_coverage_answer_too():
    """FMP et yfinance répondent 404 -> le titre n'est pas couvert, même étiquette."""
    response = _make_client(
        _FMP(estimates=TickerNotFoundError()),
        _YF([], estimates=TickerNotFoundError()),
    ).get("/api/v1/ticker/ZZZZ/analyst-estimates")

    assert response.status_code == 404
    assert response.json()["error"] == "data_unavailable"


def test_estimates_still_serve_the_fmp_forecasts_when_covered():
    """Non-régression : le chemin nominal rend bien des PRÉVISIONS."""
    forecasts = [{"symbol": "AAPL", "date": "2030-09-27", "revenueAvg": 664296666667}]
    body = _make_client(_FMP(estimates=forecasts), _YF([])).get(
        "/api/v1/ticker/AAPL/analyst-estimates"
    ).json()

    assert body["source"] == "fmp"
    assert body["family"] == "analyst_estimates"
    assert body["data"][0]["revenueAvg"] == 664296666667

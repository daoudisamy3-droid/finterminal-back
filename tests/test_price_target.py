"""Price target : MÊME donnée, deux formes — donc un vrai normalizer.

À distinguer d'`analyst_estimates`, où FMP sert des prévisions de chiffres
(revenueAvg, epsAvg…) et yfinance un comptage d'avis (strongBuy, buy, hold…).
Ces deux-là ne sont pas deux formats d'une même donnée mais deux données
différentes : aucun normalizer ne peut les réconcilier sans en fabriquer une.
Elles sont séparées ailleurs. Ici, les deux sources répondent à la même
question — quel consensus de cible de cours — donc traduire est légitime.

Mesuré en prod avant correctif, sur le MÊME endpoint :

    /ticker/AAPL/price-target  source=fmp       type=list
    /ticker/EOG/price-target   source=yfinance  type=dict

Type différent ET noms de champs différents. Le front reniflait la source
(`useTickerPriceTarget.js` : `if (Array.isArray(d))` … `else` …).

Les fixtures de `tests/fixtures/quote/` sont des payloads RÉELS (cf. `_meta`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.exceptions import SourceUnavailableError
from app.services import normalize

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quote"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["payload"]


def _make_client(fmp: object, yfsvc: object) -> "TestClient":
    """Monte le routeur ticker sur une app minimale, sans lifespan ni base."""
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


def test_the_yfinance_price_target_takes_the_fmp_shape():
    """Fixture réelle EOG : dict yfinance -> liste FMP à 1 objet."""
    rows = normalize.yfinance_price_target_to_fmp(_fixture("price_target_yfinance_EOG"), "EOG")

    assert isinstance(rows, list) and len(rows) == 1
    row = rows[0]
    assert row["symbol"] == "EOG"
    assert row["targetConsensus"] == 158.51852
    assert row["targetHigh"] == 193.0
    assert row["targetLow"] == 127.0
    assert row["numberOfAnalystOpinions"] == 27


def test_the_median_stays_null_and_is_never_the_mean():
    """yfinance ne publie pas de médiane. Y recopier la moyenne serait un faux.

    Sur AAPL, FMP publie les deux et elles diffèrent de 5,7 % (340,72 contre
    360). Moyenne et médiane divergent d'autant plus que les cibles sont
    dispersées — c'est-à-dire précisément quand la médiane serait utile.
    """
    row = normalize.yfinance_price_target_to_fmp(_fixture("price_target_yfinance_EOG"), "EOG")[0]

    assert row["targetMedian"] is None
    assert row["targetMedian"] != row["targetConsensus"]

    fmp_row = _fixture("price_target_fmp_AAPL")[0]
    assert fmp_row["targetMedian"] != fmp_row["targetConsensus"]


def test_both_sources_expose_exactly_the_same_keys():
    """L'invariant d'enveloppe : le front ne doit plus renifler la source."""
    fmp_row = _fixture("price_target_fmp_AAPL")[0]
    yf_row = normalize.yfinance_price_target_to_fmp(_fixture("price_target_yfinance_EOG"), "EOG")[0]

    for key in ("symbol", "targetHigh", "targetLow", "targetConsensus", "targetMedian"):
        assert key in fmp_row, key
        assert key in yf_row, key
    # La seule différence est additive, et dans ce sens-là uniquement.
    assert set(yf_row) - set(fmp_row) == set(normalize._PRICE_TARGET_EXTRA_KEYS)
    assert set(fmp_row) - set(yf_row) == set()


def test_the_analyst_count_is_kept_because_it_qualifies_the_consensus():
    """Clé additive : FMP ne la fournit pas, la perdre serait jeter la donnée.

    Un consensus à 27 analystes et un consensus à 8 ne se lisent pas pareil.
    """
    eog = normalize.yfinance_price_target_to_fmp(_fixture("price_target_yfinance_EOG"), "EOG")[0]
    rio = normalize.yfinance_price_target_to_fmp(_fixture("price_target_yfinance_RIO"), "RIO")[0]

    assert eog["numberOfAnalystOpinions"] == 27
    assert rio["numberOfAnalystOpinions"] == 8


@pytest.mark.parametrize(
    "info",
    [
        None,
        {},
        {"numberOfAnalystOpinions": 12},
        {"targetMeanPrice": None, "targetHighPrice": None, "targetLowPrice": None},
    ],
    ids=["none", "vide", "compteur-seul", "trois-cibles-nulles"],
)
def test_no_usable_target_gives_an_empty_list_not_a_row_of_nulls(info):
    """Une ligne de `null` n'est pas un consensus, c'est un vide déguisé."""
    assert normalize.yfinance_price_target_to_fmp(info, "X") == []


def test_a_single_usable_target_is_enough_to_serve_a_row():
    """Partiel n'est pas vide : une cible connue vaut mieux que rien."""
    rows = normalize.yfinance_price_target_to_fmp({"targetHighPrice": 200.0}, "X")

    assert len(rows) == 1
    assert rows[0]["targetHigh"] == 200.0
    assert rows[0]["targetConsensus"] is None
    assert rows[0]["targetLow"] is None


def test_string_targets_are_coerced_and_junk_becomes_null():
    """Les cibles passent par `_to_float` : `"193.0"` vaut 193.0, `"n/a"` vaut null."""
    rows = normalize.yfinance_price_target_to_fmp(
        {"targetMeanPrice": "158.5", "targetHighPrice": "n/a", "targetLowPrice": 127}, "X"
    )

    assert rows[0]["targetConsensus"] == 158.5
    assert rows[0]["targetHigh"] is None
    assert rows[0]["targetLow"] == 127.0


class _PriceTargetFMP:
    """FMP saine : sert le payload réel capturé en prod."""

    def __init__(self, payload) -> None:
        self.payload = payload

    async def get_price_target(self, symbol: str):
        return self.payload


class _PriceTargetDownFMP:
    async def get_price_target(self, symbol: str):
        raise SourceUnavailableError("fmp", "HTTP 403 (plan)")


class _PriceTargetYF:
    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def get_price_target(self, symbol: str):
        self.calls.append(symbol)
        return self.payload


def test_the_route_serves_the_fmp_shape_whichever_source_answers():
    """Bout en bout : AAPL par FMP, EOG par yfinance, même contrat."""
    from_fmp = _make_client(
        _PriceTargetFMP(_fixture("price_target_fmp_AAPL")), _PriceTargetYF(None)
    ).get("/api/v1/ticker/AAPL/price-target").json()

    yf = _PriceTargetYF(_fixture("price_target_yfinance_EOG"))
    from_yf = _make_client(_PriceTargetDownFMP(), yf).get(
        "/api/v1/ticker/EOG/price-target"
    ).json()

    assert from_fmp["source"] == "fmp"
    assert from_yf["source"] == "yfinance"
    assert yf.calls == ["EOG"]

    for body in (from_fmp, from_yf):
        assert isinstance(body["data"], list)
        row = body["data"][0]
        for key in ("symbol", "targetHigh", "targetLow", "targetConsensus", "targetMedian"):
            assert key in row, key

    assert from_fmp["data"][0]["targetConsensus"] == 340.72
    assert from_yf["data"][0]["targetConsensus"] == 158.51852


def test_the_route_answers_200_with_an_empty_list_when_nobody_covers_the_ticker():
    """Pas de couverture analyste = un fait, pas une panne.

    `try_sources` ne bascule que sur exception : le `[]` du normalizer est
    servi tel quel, en 200. C'est le comportement voulu.
    """
    body = _make_client(_PriceTargetDownFMP(), _PriceTargetYF({})).get(
        "/api/v1/ticker/EOG/price-target"
    ).json()

    assert body["source"] == "yfinance"
    assert body["data"] == []

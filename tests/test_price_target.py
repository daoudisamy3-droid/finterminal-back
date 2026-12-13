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


ANALYSTS = Path(__file__).resolve().parent / "fixtures" / "analysts"


def _v2(name: str) -> dict:
    """Payload v2 RÉEL de `YFinanceService.get_price_target` (2026-09-16)."""
    return json.loads((ANALYSTS / f"price_target_{name}.json").read_text(encoding="utf-8"))["payload"]


def test_the_yfinance_price_target_takes_the_fmp_shape():
    """Fixture réelle EOG (v2) : dict yfinance -> liste FMP à 1 objet."""
    rows = normalize.yfinance_price_target_to_fmp(_v2("eog"), "EOG")

    assert isinstance(rows, list) and len(rows) == 1
    row = rows[0]
    assert row["symbol"] == "EOG"
    assert row["targetConsensus"] == 161.39285
    assert row["targetHigh"] == 193.0
    assert row["targetLow"] == 134.0
    assert row["targetMedian"] == 157.0
    assert row["numberOfAnalystOpinions"] == 28


def test_the_median_is_now_served_and_is_not_the_mean():
    """La v1 concluait « yfinance ne publie pas de médiane » : c'était le fetcher.

    `analyst_price_targets` la porte. Mesuré le 2026-09-16 : AAPL 335,0 contre
    une moyenne de 327,20. Elle reste une valeur DISTINCTE, jamais recopiée.
    """
    row = normalize.yfinance_price_target_to_fmp(_v2("aapl"), "AAPL")[0]

    assert row["targetMedian"] == 335.0
    assert row["targetMedian"] != row["targetConsensus"]


def test_an_absent_median_stays_null_and_is_never_the_mean():
    """La règle d'origine tient : médiane absente -> `null`, pas la moyenne."""
    payload = {"targets": {"high": 193.0, "low": 134.0, "mean": 161.4, "median": None}}
    row = normalize.yfinance_price_target_to_fmp(payload, "EOG")[0]

    assert row["targetMedian"] is None
    assert row["targetConsensus"] == 161.4


def test_both_sources_expose_exactly_the_same_keys():
    """L'invariant d'enveloppe : le front ne doit plus renifler la source."""
    fmp_row = _fixture("price_target_fmp_AAPL")[0]
    yf_row = normalize.yfinance_price_target_to_fmp(_v2("eog"), "EOG")[0]

    for key in ("symbol", "targetHigh", "targetLow", "targetConsensus", "targetMedian"):
        assert key in fmp_row, key
        assert key in yf_row, key
    # La seule différence est additive, et dans ce sens-là uniquement.
    assert set(yf_row) - set(fmp_row) == set(normalize._PRICE_TARGET_EXTRA_KEYS)
    assert set(fmp_row) - set(yf_row) == set()


def test_the_current_price_is_never_served_from_a_twelve_hour_cache():
    """`current` est dans la source et PAS dans la réponse : un prix caché 12 h est faux."""
    payload = {"targets": {"high": 74.0, "low": 40.0, "mean": 48.94, "median": 44.0,
                           "current": 34.21}}
    row = normalize.yfinance_price_target_to_fmp(payload, "AIXA.DE")[0]

    assert 34.21 not in row.values()
    assert "current" not in row and "currentPrice" not in row


def test_the_analyst_count_is_kept_because_it_qualifies_the_consensus():
    """Clé additive : FMP ne la fournit pas, la perdre serait jeter la donnée.

    Un consensus à 28 analystes et un consensus à 9 ne se lisent pas pareil.
    """
    eog = normalize.yfinance_price_target_to_fmp(_v2("eog"), "EOG")[0]
    rio = normalize.yfinance_price_target_to_fmp(_v2("rio"), "RIO")[0]

    assert eog["numberOfAnalystOpinions"] == 28
    assert rio["numberOfAnalystOpinions"] == 9


def test_the_listing_currency_is_the_one_of_the_targets():
    """RIO.L : objectifs en PENCE (7 575), là où l'ADR RIO est à 104 dollars."""
    rio_l = normalize.yfinance_price_target_to_fmp(_v2("rio_l"), "RIO.L")[0]
    rio = normalize.yfinance_price_target_to_fmp(_v2("rio"), "RIO")[0]

    assert rio_l["targetConsensus"] > 50 * rio["targetConsensus"]


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"numberOfAnalystOpinions": 12},
        {"targets": {}, "numberOfAnalystOpinions": 12},
        {"targets": {"high": None, "low": None, "mean": None, "median": None}},
        {"targets": "junk"},
    ],
    ids=["none", "vide", "compteur-seul", "cibles-vides", "quatre-cibles-nulles", "cibles-illisibles"],
)
def test_no_usable_target_gives_an_empty_list_not_a_row_of_nulls(payload):
    """Une ligne de `null` n'est pas un consensus, c'est un vide déguisé."""
    assert normalize.yfinance_price_target_to_fmp(payload, "X") == []


def test_a_single_usable_target_is_enough_to_serve_a_row():
    """Partiel n'est pas vide : une cible connue vaut mieux que rien."""
    rows = normalize.yfinance_price_target_to_fmp({"targets": {"high": 200.0}}, "X")

    assert len(rows) == 1
    assert rows[0]["targetHigh"] == 200.0
    assert rows[0]["targetConsensus"] is None
    assert rows[0]["targetLow"] is None
    assert rows[0]["numberOfAnalystOpinions"] is None


def test_string_targets_are_coerced_and_junk_becomes_null():
    """Les cibles passent par `_to_float` : `"193.0"` vaut 193.0, `"n/a"` vaut null."""
    rows = normalize.yfinance_price_target_to_fmp(
        {"targets": {"mean": "158.5", "high": "n/a", "low": 127}}, "X"
    )

    assert rows[0]["targetConsensus"] == 158.5
    assert rows[0]["targetHigh"] is None
    assert rows[0]["targetLow"] == 127.0


def test_the_price_target_cache_key_carries_a_shape_version():
    """Le payload caché a changé de forme (v1 -> v2) : la clé doit le dire.

    Sans bump, les entrées v1 écrites sous `fundamentals` (7 jours) seraient
    relues comme un payload v2 — et le normalizer rendrait `[]` pendant une
    semaine sur tout titre déjà chaud.
    """
    import inspect

    from app.services.yfinance_service import YFinanceService

    assert YFinanceService._PRICE_TARGET_CACHE_VERSION == "v2"
    source = inspect.getsource(YFinanceService.get_price_target)
    assert "_PRICE_TARGET_CACHE_VERSION" in source
    assert '"price_target",' in source  # clé de TTL dédiée, plus `fundamentals`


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

    yf = _PriceTargetYF(_v2("eog"))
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
    assert from_yf["data"][0]["targetConsensus"] == 161.39285
    assert from_yf["data"][0]["targetMedian"] == 157.0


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


# D158 : yfinance en tête, parce qu'il publie le compte d'analystes avec les
# montants (docs/phase0/objectif-comptes.md : 12 titres servis par FMP, 12
# rendus par yfinance avec un compte, moyennes à 9,4 % au plus).


class _CountingFMP:
    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def get_price_target(self, symbol: str):
        self.calls.append(symbol)
        return self.payload


class _DownPriceTargetYF:
    async def get_price_target(self, symbol: str):
        raise SourceUnavailableError("yfinance", "HTTP 429")


def test_yfinance_answers_first_and_carries_the_analyst_count():
    fmp = _CountingFMP(_fixture("price_target_fmp_AAPL"))

    body = _make_client(fmp, _PriceTargetYF(_v2("aapl"))).get(
        "/api/v1/ticker/AAPL/price-target"
    ).json()

    assert body["source"] == "yfinance"
    assert body["data"][0]["numberOfAnalystOpinions"] >= 1
    assert fmp.calls == []


def test_fmp_still_serves_when_yfinance_fails():
    body = _make_client(
        _CountingFMP(_fixture("price_target_fmp_AAPL")), _DownPriceTargetYF()
    ).get("/api/v1/ticker/AAPL/price-target").json()

    assert body["source"] == "fmp"
    assert body["data"][0]["targetConsensus"] == 340.72
    assert "numberOfAnalystOpinions" not in body["data"][0]


def test_fmp_is_still_asked_when_yfinance_comes_back_empty():
    """Un vide de yfinance ne lève pas : sans cette seconde demande, un raté
    muet de Yahoo effacerait un objectif que FMP publie."""
    body = _make_client(
        _CountingFMP(_fixture("price_target_fmp_AAPL")), _PriceTargetYF({})
    ).get("/api/v1/ticker/AAPL/price-target").json()

    assert body["source"] == "fmp"
    assert body["data"][0]["targetConsensus"] == 340.72


def test_an_empty_fmp_does_not_take_over_an_empty_yfinance():
    body = _make_client(_CountingFMP([]), _PriceTargetYF({})).get(
        "/api/v1/ticker/EOG/price-target"
    ).json()

    assert body["source"] == "yfinance"
    assert body["data"] == []

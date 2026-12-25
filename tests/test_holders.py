"""Tests OFFLINE de l'enveloppe holders v2 — aucun réseau, aucune base réelle.

Couvre :
- assemblage du payload (fonction pure `build_payload`)
- honnêteté des sources, champ par champ
- discipline null vs 0
- endpoint : gate non-US, forme du payload, dégradation sans base, cache

Les valeurs de breadth sont des mesures réelles issues des jeux structurés SEC
(cf. `tests/test_thirteenf.py` pour la table complète).
"""

from __future__ import annotations

import asyncio

import pytest
from curl_cffi.requests import Response
from fastapi.testclient import TestClient
from yfinance.scrapers.holders import Holders

from app.services import holders as holders_module
from app.services.holders import SOURCE_YFINANCE, build_payload, get_holders
from app.services.thirteenf import (
    BREADTH_DOWN,
    BREADTH_STABLE,
    SOURCE_SEC_BULK,
)
from app.services.yfinance_service import YFinanceService

# Ligne `thirteenf_breadth` telle que le script l'écrit pour EOG, Q1-2026.
BREADTH_EOG = {
    "symbol": "EOG",
    "period": "2026-03-31",
    "investors_holding": 1599,
    "previous_period": "2025-12-31",
    "previous_investors_holding": 1481,
    "pct_change": 7.9676,
    "quarter_median_pct_change": 3.371,
    "excess_vs_median": 4.5966,
    "cusips": ["26875P101"],
    "source_dataset": "01mar2026-31may2026_form13f",
    "snapshot_date": "2026-08-18",
}

BREADTH_CRWD = {
    **BREADTH_EOG,
    "symbol": "CRWD",
    "investors_holding": 2053,
    "previous_investors_holding": 2108,
    "pct_change": -2.6091,
    "excess_vs_median": -5.9801,
    "cusips": ["22788C105"],
}

YF_BLOCK = {
    "institutional_ownership_pct": 98.022,
    # D265 : la part institutionnelle porte sa raison d'absence, comme sa
    # voisine, et les lignes portent leur devise. Ce bloc est en dollars, donc
    # `value_usd` reste servi — c'est le cas US, inchangé.
    "institutional_ownership_unavailable_reason": None,
    "insiders_ownership_pct": 0.285,
    "insiders_ownership_unavailable_reason": None,
    "quote_currency": "USD",
    "holder_row_units": dict(holders_module.HOLDER_ROW_UNITS),
    "top_institutional": [
        {
            "holder": "Capital World Investors",
            "shares": 55451748,
            "pct_out": 0.1057,
            "value_usd": 8104272631.0,
            "date_reported": "2026-06-30",
            "source": "yfinance",
        }
    ],
    "top_mutualfund": [
        {
            "holder": "Vanguard Total Stock Market Index Fund",
            "shares": 12000000,
            "pct_out": 0.0195,
            "value_usd": 1700000000.0,
            "date_reported": "2026-06-30",
            "source": "yfinance",
        }
    ],
}

YF_BLOCK_EMPTY = {
    "institutional_ownership_pct": None,
    "institutional_ownership_unavailable_reason": "not_published_by_source",
    "insiders_ownership_pct": None,
    "insiders_ownership_unavailable_reason": "not_published_by_source",
    "quote_currency": None,
    "holder_row_units": dict(holders_module.HOLDER_ROW_UNITS),
    "top_institutional": [],
    "top_mutualfund": [],
}


# ---------------------------------------------------------------------------
# build_payload — logique pure
# ---------------------------------------------------------------------------


def test_payload_with_breadth_is_sourced_sec_bulk():
    payload = build_payload("EOG", BREADTH_EOG, YF_BLOCK)
    assert payload["source"] == SOURCE_SEC_BULK
    assert payload["symbol"] == "EOG"
    assert payload["family"] == "holders"
    assert payload["cached"] is False


def test_payload_exposes_quarter_and_dataset_provenance():
    data = build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]
    assert data["as_of_quarter"] == "2026-Q1"
    assert data["as_of_source_dataset"] == "01mar2026-31may2026_form13f"
    assert data["snapshot_date"] == "2026-08-18"


def test_aggregate_carries_counts_and_qoq_delta():
    agg = build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]["aggregate"]
    assert agg["investors_holding"] == 1599
    assert agg["previous_investors_holding"] == 1481
    assert agg["investors_holding_change_qoq"] == 118


def test_aggregate_sources_are_per_field():
    """L'agrégat mêle deux provenances : chacune doit être nommée."""
    agg = build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]["aggregate"]
    assert agg["sources"]["institutional_ownership_pct"] == SOURCE_YFINANCE
    assert agg["sources"]["investors_holding"] == SOURCE_SEC_BULK
    assert agg["sources"]["investors_holding_change_qoq"] == SOURCE_SEC_BULK


def test_absent_field_has_no_source():
    """Un champ null n'a pas de source : ne jamais créditer qui n'a rien fourni."""
    agg = build_payload("EOG", None, YF_BLOCK_EMPTY)["data"]["aggregate"]
    assert agg["institutional_ownership_pct"] is None
    assert agg["sources"]["institutional_ownership_pct"] is None
    assert agg["sources"]["investors_holding"] is None


def test_insiders_share_is_served_beside_the_institutions_with_its_source():
    """D97 : la part des initiés sort du MÊME relevé `info` que celle des
    institutions, dans la même unité (pourcentage). Publiée sur 21 titres sur
    21 au panel du 2026-12-05 (`docs/phase0/part-dirigeants.md`)."""
    agg = build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]["aggregate"]
    assert agg["insiders_ownership_pct"] == 0.285
    assert agg["insiders_ownership_unavailable_reason"] is None
    assert agg["sources"]["insiders_ownership_pct"] == SOURCE_YFINANCE


def test_absent_insiders_share_has_a_reason_and_no_source():
    agg = build_payload("EOG", None, YF_BLOCK_EMPTY)["data"]["aggregate"]
    assert agg["insiders_ownership_pct"] is None
    assert agg["insiders_ownership_unavailable_reason"] == "not_published_by_source"
    assert agg["sources"]["insiders_ownership_pct"] is None


@pytest.mark.parametrize(
    ("held", "expected"),
    [
        (0.20222999, (20.222999, None)),  # NAVN au 2026-12-05
        (0.0, (0.0, None)),  # 0 est une mesure
        (1.0, (100.0, None)),
        (None, (None, "not_published_by_source")),
        (1.2, (None, "out_of_bounds")),
        (-0.01, (None, "out_of_bounds")),
        (float("nan"), (None, "out_of_bounds")),
        ("0.1", (None, "out_of_bounds")),
    ],
)
def test_insiders_fraction_outside_zero_one_is_refused_not_clamped(held, expected):
    """§2 P2 : une fraction hors de [0, 1] sort `null` avec sa raison, jamais
    bornée. 0 hors bornes sur 21 au panel : la garde n'a encore rien refusé."""
    from app.services.holders import insiders_pct

    value, reason = insiders_pct(held)
    assert reason == expected[1]
    assert value == pytest.approx(expected[0]) if expected[0] is not None else value is None


def test_signal_verdict_on_real_measurements():
    assert build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]["signal"][
        "verdict"
    ] == BREADTH_STABLE
    assert build_payload("CRWD", BREADTH_CRWD, YF_BLOCK)["data"]["signal"][
        "verdict"
    ] == BREADTH_DOWN


def test_payload_without_breadth_degrades_to_yfinance_honestly():
    """Sans breadth, l'enveloppe ET le signal disent yfinance, pas sec_bulk."""
    payload = build_payload("EOG", None, YF_BLOCK)
    assert payload["source"] == SOURCE_YFINANCE
    assert payload["data"]["signal"]["source"] == SOURCE_YFINANCE
    assert payload["data"]["signal"]["verdict"] is None
    assert payload["data"]["as_of_quarter"] is None
    # Le bloc yfinance reste servi : la dégradation n'est pas une panne.
    assert payload["data"]["aggregate"]["institutional_ownership_pct"] == 98.022
    assert len(payload["data"]["top_holders"]) == 1


def test_no_breadth_means_null_verdict_not_stable():
    signal = build_payload("EOG", None, YF_BLOCK)["data"]["signal"]
    assert signal["verdict"] is None
    assert signal["verdict"] != BREADTH_STABLE
    assert signal["materiality_threshold"] is None


def test_qoq_delta_is_null_when_previous_quarter_missing():
    breadth = {**BREADTH_EOG, "previous_investors_holding": None, "excess_vs_median": None}
    agg = build_payload("EOG", breadth, YF_BLOCK)["data"]["aggregate"]
    assert agg["investors_holding_change_qoq"] is None
    assert agg["sources"]["investors_holding_change_qoq"] is None
    assert agg["investors_holding"] == 1599  # le comptage courant reste servi


def test_top_holders_are_passed_through_with_their_source():
    data = build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"]
    assert data["top_holders"][0]["source"] == "yfinance"
    assert data["top_mutual_funds"][0]["holder"].startswith("Vanguard")


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


class _YfMock:
    async def get_info(self, symbol):
        return {"heldPercentInstitutions": 0.98022, "heldPercentInsiders": 0.00285}

    async def get_institutional_holders(self, symbol):
        return [
            {
                "Holder": "Capital World Investors",
                "Shares": 55451748,
                "pctHeld": 0.1057,
                "Value": 8104272631,
                "Date Reported": "2026-06-30",
            }
        ]

    async def get_mutualfund_holders(self, symbol):
        return [
            {
                "Holder": "Vanguard Total Stock Market Index Fund",
                "Shares": 12000000,
                "pctHeld": 0.0195,
                "Value": 1700000000,
                "Date Reported": "2026-06-30",
            }
        ]

    async def close(self):
        pass


@pytest.fixture
def client_with_mocks(monkeypatch):
    """TestClient avec yfinance mocké et AUCUNE base.

    `AsyncSessionLocal` est forcé à None explicitement : s'appuyer sur
    l'absence de `DATABASE_URL` dans l'environnement rendrait ces tests
    dépendants de la machine — ils passaient tant que la table n'existait pas,
    et cassaient dès qu'une base était configurée en local.
    """
    import app.db.database as db_module
    import app.main as main_module

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    with TestClient(main_module.app) as client:
        main_module.app.state.yfinance = _YfMock()
        yield client


def test_holders_serves_a_NON_US_ticker_and_NAMES_what_the_13F_cannot_say(
    client_with_mocks,
):
    """La grille US tombe sur une MESURE, pas par confort.

    Mesuré le 2026-11-09 sur 30 cotations locales hors US
    (`docs/phase0/inities-hors-us.md` §5) : `institutional_holders` et
    `mutualfund_holders` répondent 27 fois sur 30, à 40 jours d'âge médian, et
    `heldPercentInstitutions` est servi 7 fois sur 7 des titres sondés. Les trois
    jambes yfinance de cet endpoint servent donc l'étranger — c'est le précédent
    de `/fundamentals/long` et `/quality`, dont la fermeture a sauté quand une
    jambe mesurée a répondu.

    Ce que la breadth 13F ne peut pas dire hors US est NOMMÉ, jamais laissé en
    `null` muet : un 13F est déposé par un gérant américain, donc un émetteur
    étranger n'y est pas compté, et c'est un fait définitif, pas un trou
    d'ingestion.
    """
    response = client_with_mocks.get("/api/v1/ticker/AIXA.DE/holders")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AIXA.DE"
    assert body["source"] == SOURCE_YFINANCE
    data = body["data"]
    assert data["breadth_unavailable_reason"] == "out_of_us_coverage"
    assert data["signal"]["verdict"] is None
    # Les détenteurs, eux, sont servis : c'est tout l'intérêt de l'ouverture.
    assert data["top_holders"] and data["top_mutual_funds"]


def test_a_US_ticker_without_a_breadth_row_says_so_DIFFERENTLY(client_with_mocks):
    """Deux absences, deux raisons. « Le 13F ne couvre pas cet émetteur » est
    définitif ; « le trimestre n'est pas ingéré » se répare par un refresh.
    Les fondre enverrait chercher la panne au mauvais endroit."""
    body = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()
    assert body["data"]["breadth_unavailable_reason"] == "no_breadth_row"


def test_holders_without_database_degrades_to_yfinance(client_with_mocks):
    """Sans base, pas de breadth : 200, verdict null, source honnête."""
    response = client_with_mocks.get("/api/v1/ticker/EOG/holders")
    assert response.status_code == 200
    body = response.json()

    assert body["source"] == SOURCE_YFINANCE
    assert body["data"]["signal"]["source"] == SOURCE_YFINANCE
    assert body["data"]["signal"]["verdict"] is None
    assert body["data"]["as_of_quarter"] is None
    assert body["data"]["aggregate"]["institutional_ownership_pct"] == pytest.approx(
        98.022, abs=0.01
    )
    assert len(body["data"]["top_holders"]) == 1


def test_holders_endpoint_serves_the_insiders_share_in_percent(client_with_mocks):
    agg = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()["data"]["aggregate"]
    assert agg["insiders_ownership_pct"] == pytest.approx(0.285, abs=1e-9)
    assert agg["sources"]["insiders_ownership_pct"] == SOURCE_YFINANCE


def test_holders_cache_key_moved_with_the_insiders_share():
    """La forme de l'agrégat change : sans bump, un titre déjà chaud servirait
    sept jours l'agrégat sans la part des initiés (le cas de la PR #18).

    D265 : v5 → v6. Les lignes de détenteur changent de forme — `value_usd` ne
    porte plus le montant hors dollar, `value` et `value_currency` le portent —
    et un payload déjà chaud aurait servi des euros sous un nom qui dit dollars
    pendant les sept jours du TTL.
    """
    from app.services.holders import _CACHE_KEY_VERSION

    assert _CACHE_KEY_VERSION == "v6"


def test_holders_endpoint_never_reports_sec_bulk_without_data(client_with_mocks):
    """Le mensonge corrigé en PR-A ne doit pas revenir sous un autre nom."""
    body = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()
    assert body["source"] != SOURCE_SEC_BULK
    assert body["data"]["aggregate"]["sources"]["investors_holding"] is None


def test_holders_payload_shape_is_stable(client_with_mocks):
    data = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()["data"]
    assert set(data) == {
        # Entrée au lot 7b, avec le bump `_CACHE_KEY_VERSION` v3 → v4 qu'un
        # changement de forme exige : sans lui, tout ticker déjà chaud aurait
        # servi l'ancienne forme pendant les 7 jours du TTL.
        "breadth_unavailable_reason",
        "as_of_quarter",
        "as_of_source_dataset",
        "snapshot_date",
        "aggregate",
        "signal",
        # D265 : la devise des montants, et l'unité de chaque champ des lignes.
        # `pct_out` est une FRACTION là où les deux parts de `aggregate` sont
        # des POURCENTAGES — mesuré sur AIXA.DE, 0,0146 à côté de 63,106.
        "quote_currency",
        "holder_row_units",
        "top_holders",
        "top_mutual_funds",
    }


def test_holders_serves_breadth_when_the_table_has_a_row(monkeypatch):
    """Chemin nominal : une ligne en base → source sec_bulk et verdict calculé."""
    import app.db.database as db_module
    import app.services.holders as holders_module

    async def _fake_breadth(symbol, session_factory):
        return BREADTH_CRWD if symbol == "CRWD" else None

    monkeypatch.setattr(holders_module, "_fetch_breadth", _fake_breadth)
    monkeypatch.setattr(db_module, "AsyncSessionLocal", object())

    import app.main as main_module

    with TestClient(main_module.app) as client:
        main_module.app.state.yfinance = _YfMock()
        body = client.get("/api/v1/ticker/CRWD/holders").json()

    assert body["source"] == SOURCE_SEC_BULK
    signal = body["data"]["signal"]
    assert signal["verdict"] == BREADTH_DOWN
    assert signal["source"] == SOURCE_SEC_BULK
    assert signal["excess_vs_median"] == pytest.approx(-5.98, abs=0.01)
    assert signal["quarter_median_pct_change"] == pytest.approx(3.371, abs=0.001)
    assert body["data"]["as_of_quarter"] == "2026-Q1"
    assert body["data"]["aggregate"]["investors_holding_change_qoq"] == -55


def test_holders_cache_flips_to_true_on_second_call(client_with_mocks):
    import app.main as main_module

    if not getattr(main_module.app.state.cache, "enabled", False):
        pytest.skip("Cache Redis désactivé dans cet env de test")
    first = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()
    second = client_with_mocks.get("/api/v1/ticker/EOG/holders").json()
    assert first["cached"] is False
    assert second["cached"] is True


def test_the_reason_for_an_absent_breadth_is_in_the_PURE_payload():
    """La raison est décidée là où la forme est décidée, pas dans la route."""
    non_us = build_payload("AIXA.DE", None, YF_BLOCK, us_covered=False)["data"]
    assert non_us["breadth_unavailable_reason"] == "out_of_us_coverage"
    us = build_payload("EOG", None, YF_BLOCK, us_covered=True)["data"]
    assert us["breadth_unavailable_reason"] == "no_breadth_row"
    # Une breadth présente n'a aucune raison d'absence à donner.
    assert build_payload("EOG", BREADTH_EOG, YF_BLOCK)["data"][
        "breadth_unavailable_reason"
    ] is None


def test_a_NON_US_ticker_never_carries_a_sec_bulk_source():
    """Le pire défaut possible ici : annoncer une source qui n'a rien fourni."""
    payload = build_payload("AIXA.DE", None, YF_BLOCK, us_covered=False)
    assert payload["source"] == SOURCE_YFINANCE
    sources = payload["data"]["aggregate"]["sources"]
    assert sources["investors_holding"] is None
    assert sources["previous_investors_holding"] is None
    assert sources["investors_holding_change_qoq"] is None


# ---------------------------------------------------------------------------
# D68 : une jambe en échec ne se garde pas 7 jours
# ---------------------------------------------------------------------------


class _MemoryCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


async def _raise(symbol):
    raise TimeoutError("delai depasse")


async def _empty(symbol):
    return []


@pytest.mark.parametrize(
    "leg", ["get_info", "get_institutional_holders", "get_mutualfund_holders"]
)
def test_a_failed_yfinance_leg_is_served_but_NOT_cached(leg):
    """Mesuré (`scripts/measure_holders_panne_cache.py`) : une panne était
    gardée 604 800 s et relue comme « aucun détenteur »."""
    yf = _YfMock()
    setattr(yf, leg, _raise)
    cache = _MemoryCache()
    payload = asyncio.run(get_holders("EOG", cache, yf))
    assert payload["family"] == "holders"
    assert cache.store == {}


def test_an_EMPTY_answer_is_an_answer_and_stays_cached():
    """Vide sans exception n'est pas une panne : 3 cotations sur 30 hors US
    n'ont aucun détenteur chez Yahoo."""
    yf = _YfMock()
    yf.get_institutional_holders = _empty
    yf.get_mutualfund_holders = _empty
    cache = _MemoryCache()
    asyncio.run(get_holders("EOG", cache, yf))
    assert asyncio.run(get_holders("EOG", cache, yf))["cached"] is True


# ---------------------------------------------------------------------------
# D69 : une base en panne ne se garde pas 7 jours
# ---------------------------------------------------------------------------


def _broken_session():
    raise ConnectionError("base injoignable")


def test_a_failed_13F_read_is_NAMED_and_not_cached():
    """Mesuré : l'erreur de base sortait en `no_breadth_row`, gardée 604 800 s
    — « trimestre non ingéré » pour une ligne qui n'avait pas été lue."""
    cache = _MemoryCache()
    payload = asyncio.run(
        get_holders("EOG", cache, _YfMock(), session_factory=_broken_session)
    )
    assert payload["data"]["breadth_unavailable_reason"] == "breadth_read_failed"
    assert payload["data"]["signal"]["verdict"] is None
    assert payload["data"]["top_holders"]
    assert cache.store == {}


def test_a_failed_13F_read_changes_NOTHING_outside_US_coverage():
    """Hors US, la base n'avait rien à dire : la réponse est entière et gardée."""
    cache = _MemoryCache()
    payload = asyncio.run(
        get_holders("AIXA.DE", cache, _YfMock(), session_factory=_broken_session)
    )
    assert payload["data"]["breadth_unavailable_reason"] == "out_of_us_coverage"
    assert cache.store


def test_a_real_HTTP_error_from_Yahoo_is_NOT_cached(monkeypatch):
    """Garde de dépendance. `yfinance` prétend avaler l'HTTPError et rendre des
    tableaux vides ; avec `curl_cffi` 0.7.4 l'erreur n'a pas de `response`, son
    gestionnaire lève, et rien n'est gardé. Une montée de version qui attacherait
    la réponse ferait rougir ce test."""

    def _http_500(self):
        response = Response()
        response.ok = False
        response.status_code = 500
        response.reason = "Internal Server Error"
        response.raise_for_status()

    monkeypatch.setattr(Holders, "_fetch", _http_500)
    cache = _MemoryCache()
    service = YFinanceService(cache)

    async def _no_info(symbol):
        return {}

    service.get_info = _no_info
    payload = asyncio.run(get_holders("EOG", cache, service))
    assert payload["data"]["top_holders"] == []
    assert cache.store == {}

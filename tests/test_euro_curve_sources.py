"""Les deux sources de la courbe euro — formes SDMX, bornage, et le registre.

Fixtures RÉELLES figées par `python -m scripts.extract_euro_curve_fixtures`.
Les ré-extraire fait bouger les nombres attendus, et c'est voulu.
"""

from __future__ import annotations

import asyncio
import io
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.services import euro_curve as ec
from app.services.bundesbank import BUNDESBANK_LIMITER, BundesbankClient
from app.services.ecb import EcbClient
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "euro_curve"


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _fixture(name: str) -> Any:
    with io.open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


def _responder(payload: Any, status: int = 200) -> Any:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=payload)

    handler.seen = seen  # type: ignore[attr-defined]
    return handler


# --- La forme SDMX de la Bundesbank n'est PAS celle de la BCE ----------------


def test_the_bundesbank_payload_puts_everything_under_data():
    """Témoin de forme. La BCE sert `dataSets` et `structure` à la RACINE ;
    la Bundesbank sert du SDMX-JSON 1.0, où tout vit sous `data`.
    """
    bb = _fixture("bundesbank_bund_10y.json")
    ecb = _fixture("ecb_yc_aaa_sr_10y.json")
    assert set(bb) == {"meta", "data"}
    assert {"dataSets", "structure"} <= set(bb["data"])
    assert {"dataSets", "structure"} <= set(ecb)


def test_the_repo_parser_returns_none_on_the_raw_bundesbank_payload():
    """Le contrôle qui prouve que le pont n'est pas décoratif.

    « Même hôte, même forme SDMX » était vrai pour les sept séries BCE déjà
    servies. Il est FAUX pour cet hôte, et ce test est ce qui empêche qu'on le
    réécrive un jour par analogie.
    """
    raw = _fixture("bundesbank_bund_10y.json")
    assert EcbClient._parse_history(raw) is None


def test_the_bridge_unwraps_data_and_the_same_parser_then_works():
    raw = _fixture("bundesbank_bund_10y.json")
    history = EcbClient._parse_history(raw["data"])
    assert history is not None
    assert len(history) == 5
    assert all(isinstance(d, date) and isinstance(v, float) for d, v in history)


def test_the_client_serves_the_bund_history_from_the_real_payload():
    client = BundesbankClient(FakeCache())
    handler = _responder(_fixture("bundesbank_bund_10y.json"))
    attach_mock(client, handler)
    history = run(
        client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23))
    )
    assert history is not None
    assert len(history) == 5
    assert history == sorted(history)


# --- Les deux pièges mesurés sur cet hôte -----------------------------------


def test_the_client_bounds_by_dates_and_never_by_a_count():
    """`lastNObservations=5000` rend 3 472 observations depuis 2013 quand
    `startPeriod=1990-01-01` en rend 7 416 depuis 1997 : le paramètre cache
    3 944 observations SANS RIEN DIRE. On borne par dates, jamais par compte.
    """
    client = BundesbankClient(FakeCache())
    handler = _responder(_fixture("bundesbank_bund_10y.json"))
    attach_mock(client, handler)
    run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23)))
    params = handler.seen[0].url.params  # type: ignore[attr-defined]
    assert params["startPeriod"] == "2026-10-01"
    assert params["endPeriod"] == "2026-10-23"
    assert "lastNObservations" not in params
    assert "firstNObservations" not in params


def test_the_client_never_sends_the_ecb_format_parameter():
    """`format=jsondata` est propre à la BCE : la Bundesbank rend **406**.
    C'est la première mesure fausse de la phase 0 — « elle ne sert pas de
    JSON » — et elle venait de ce paramètre.
    """
    client = BundesbankClient(FakeCache())
    # L'en-tête se lit sur le client RÉEL : `attach_mock` en substitue un nu et
    # perdrait exactement ce qu'on vérifie ici.
    assert client.client.headers["accept"] == "application/json"

    handler = _responder(_fixture("bundesbank_bund_10y.json"))
    attach_mock(client, handler)
    run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23)))
    assert "format" not in handler.seen[0].url.params  # type: ignore[attr-defined]


def test_the_9_10y_yield_reads_its_own_key_bounded_by_dates_and_cached_apart():
    """R11-1b : même chemin que le Bund, autre série — le rendement des titres
    fédéraux à 9-10 ans (`UMU` `R0910`), pas le zéro-coupon (`ZST` `R10XX`),
    qui s'en écarte de +12,8 pb en moyenne. Deux séries sous une même clé de
    cache se serviraient l'une pour l'autre."""
    cache = FakeCache()
    client = BundesbankClient(cache)
    handler = _responder(_fixture("bundesbank_bund_10y.json"))
    attach_mock(client, handler)
    run(client.get_bund_9_10y_yield_history(date(2026, 11, 9), date(2026, 11, 16)))
    run(client.get_bund_10y_history(date(2026, 11, 9), date(2026, 11, 16)))
    first, second = handler.seen  # type: ignore[attr-defined]
    assert first.url.path.endswith("/BBSIS/D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A")
    assert second.url.path.endswith("/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A")
    assert first.url.params["startPeriod"] == "2026-11-09"
    assert first.url.params["endPeriod"] == "2026-11-16"
    assert "lastNObservations" not in first.url.params


# --- Le client ne lève jamais ------------------------------------------------


def test_an_http_error_yields_none_never_an_exception():
    client = BundesbankClient(FakeCache())
    attach_mock(client, _responder({"status": 406}, status=406))
    assert run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23))) is None


def test_a_network_error_yields_none_never_an_exception():
    client = BundesbankClient(FakeCache())

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injoignable", request=request)

    attach_mock(client, boom)
    assert run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23))) is None


def test_a_body_that_is_not_sdmx_yields_none():
    client = BundesbankClient(FakeCache())
    attach_mock(client, _responder({"meta": {}, "data": {}}))
    assert run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23))) is None


# --- Un limiteur par fournisseur, sans exception de commodité ----------------


def test_the_bundesbank_has_its_own_rate_limiter():
    """« Un limiteur par fournisseur » n'admet pas d'exception de commodité :
    autre fournisseur, autre politique, autre sanction. La BCE n'en a pas
    (gratuite, illimitée, sans clé) — ce n'est pas une raison pour que le
    nouvel hôte emprunte celui de quelqu'un d'autre.
    """
    from app.services.cftc import CFTC_LIMITER
    from app.services.edgar import SEC_LIMITER
    from app.services.finra import FINRA_LIMITER

    for other in (SEC_LIMITER, FINRA_LIMITER, CFTC_LIMITER):
        assert BUNDESBANK_LIMITER is not other


def test_the_client_consumes_its_limiter_before_the_call():
    calls: list[int] = []

    class CountingLimiter:
        async def acquire(self) -> None:
            calls.append(1)

    client = BundesbankClient(FakeCache(), limiter=CountingLimiter())  # type: ignore[arg-type]
    attach_mock(client, _responder(_fixture("bundesbank_bund_10y.json")))
    run(client.get_bund_10y_history(date(2026, 10, 1), date(2026, 10, 23)))
    assert calls == [1]


# --- LE REGISTRE : la courbe n'entre pas dans le tableau de bord -------------


def test_the_dashboard_registry_still_holds_exactly_seven_series():
    """L'arbitrage de structure du lot. 22 clés plates (11 maturités × 2
    variantes) dans `EcbClient.SERIES` gonfleraient `get_macro_dashboard_eu`,
    **qui itère sur `SERIES`**, de 7 à 29 appels sortants pour un tableau de
    bord qui n'en affiche que sept — exactement l'écart `SERIES`/`CORE_SERIES`
    que `fred.py` a dû creuser.
    """
    assert len(EcbClient.SERIES) == 7


def test_no_curve_series_leaked_into_the_dashboard_registry():
    served = set(EcbClient.SERIES.values())
    for key in ec.curve_series_keys().values():
        assert key not in served
    assert not any(k.startswith("YC.") for k in served)


def test_the_curve_registry_holds_the_twenty_two_series():
    keys = ec.curve_series_keys()
    assert len(keys) == 22
    assert len(set(keys.values())) == 22


def test_the_dashboard_makes_one_outbound_call_per_registry_series():
    """Le garde-fou de non-régression : si quelqu'un range les séries de
    courbe dans `SERIES`, ce compte passe de 7 à 29 et le test tombe.
    """
    client = EcbClient(FakeCache())
    handler = _responder(_fixture("ecb_yc_aaa_sr_10y.json"))
    attach_mock(client, handler)
    run(client.get_macro_dashboard_eu())
    assert len(handler.seen) == len(EcbClient.SERIES) == 7  # type: ignore[attr-defined]


# --- Charger une série de courbe par sa clé SDMX -----------------------------


def test_a_curve_series_is_fetched_by_its_full_sdmx_key():
    client = EcbClient(FakeCache())
    handler = _responder(_fixture("ecb_yc_aaa_sr_10y.json"))
    attach_mock(client, handler)
    history = run(
        client.get_curve_series_history(
            ec.series_key("aaa", "SR_10Y"), date(2026, 9, 1), date(2026, 10, 22)
        )
    )
    assert history is not None and len(history) == 5
    url = str(handler.seen[0].url)  # type: ignore[attr-defined]
    assert "/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y" in url
    assert "startPeriod=2026-09-01" in url
    assert "endPeriod=2026-10-22" in url


def test_the_curve_cache_key_carries_a_shape_version_and_the_sdmx_id():
    """Les clés des séries BCE portent déjà l'identifiant SDMX complet depuis
    la PR #99, et c'est ce qui les invalide par construction quand une série
    change. Une famille neuve apporte en plus sa propre version de forme.
    """
    key = EcbClient.curve_cache_key(
        ec.series_key("aaa", "SR_10Y"), date(2026, 9, 1), date(2026, 10, 22)
    )
    assert ec.CURVE_CACHE_VERSION.upper() in key
    assert "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y".upper() in key
    assert "2026-09-01" in key and "2026-10-22" in key


def test_the_existing_series_cache_version_is_untouched():
    """Aucune série existante ne change de contenu : on ne bumpe pas un cache
    dont le contenu ne change pas, même quand le code autour change.
    """
    import app.services.ecb as ecb_module

    assert ecb_module._SERIES_CACHE_VERSION == "v2"


# --- Le témoin de l'écart officiel ------------------------------------------


def test_the_recomputed_spread_matches_the_official_ecb_series():
    """38 couples sur 38, 0 désaccord au-delà de 0,01 pb. Ici le témoin est
    figé : la série `SRS_10Y_3M` de la BCE contre `SR_10Y − SR_3M` recalculé.
    """
    official = dict(EcbClient._parse_history(_fixture("ecb_yc_srs_10y_3m.json")) or [])
    snapshot = _fixture("curve_snapshot.json")["ecb"]
    sr10 = {date.fromisoformat(d): v for d, v in snapshot["aaa/10Y"]}
    sr3m = {date.fromisoformat(d): v for d, v in snapshot["aaa/3M"]}
    compared = 0
    for day, published in official.items():
        if day not in sr10 or day not in sr3m:
            continue
        compared += 1
        assert published == pytest.approx(sr10[day] - sr3m[day], abs=1e-4)
    assert compared >= 5

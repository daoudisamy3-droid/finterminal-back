"""Volume short quotidien FINRA (chantier Parallèle, P7) — module pur, client, route.

Fixture RÉELLE : `tests/fixtures/finra_reg_sho_daily.json` est la réponse de
`otcMarket/regShoDaily` lue depuis le poste le 2026-12-11, sans clé — AAPL du
2026-11-25 au 2026-12-10 (33 lignes, 11 séances) et RIO sur trois séances.

Elle porte un trou réel et instructif : **le 26/11/2026, Thanksgiving, n'existe
pas**, et le 27 — demi-séance — existe. C'est ce qui interdit de tabuler un
calendrier de fêtes et impose de nommer les trous.

Mesures : `docs/phase0/parallele-regsho-daily.md`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import mcp_server, mcp_tools_ticker
from app.config import CACHE_TTL
from app.exceptions import OutOfCoverageError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import reg_sho_daily as rsd

ROOT = Path(__file__).parent
TODAY = date(2026, 12, 11)
FIXTURE = json.loads(
    (ROOT / "fixtures" / "finra_reg_sho_daily.json").read_text(encoding="utf-8")
)
AAPL = FIXTURE["aapl_2026_11_25_au_12_10"]
RIO = FIXTURE["rio_2026_12_08_au_12_10"]


def build(rows, *, sessions=30, start=date(2026, 11, 1), end=date(2026, 12, 12), **kw):
    return rsd.build_short_volume(
        rows,
        symbol=kw.pop("symbol", "AAPL"),
        finra_symbol=kw.pop("finra_symbol", "AAPL"),
        sessions=sessions,
        window_start=start,
        window_end=end,
        today=TODAY,
        **kw,
    )


def point(payload, jour):
    return next(p for p in payload["series"] if p["date"] == jour)


# --- module pur --------------------------------------------------------------


def test_a_session_is_the_sum_of_its_reporting_facilities_and_names_them():
    """Trois places par séance, sommées, et la somme reste vérifiable."""
    payload = build(AAPL)
    jour = "2026-12-09"
    brut = [r for r in AAPL if r["tradeReportDate"] == jour]
    assert len(brut) == 3
    p = point(payload, jour)
    assert p["short_volume"] == pytest.approx(
        sum(r["shortParQuantity"] for r in brut), abs=1e-9
    )
    assert p["total_volume"] == pytest.approx(
        sum(r["totalParQuantity"] for r in brut), abs=1e-9
    )
    assert p["short_exempt_volume"] == sum(r["shortExemptParQuantity"] for r in brut)
    assert p["facilities"] == sorted(r["reportingFacilityCode"] for r in brut)
    assert p["facilities"] == ["NCTRF", "NQTRF", "NYTRF"]


def test_fractional_volumes_are_served_whole_never_rounded():
    """61,8 % des lignes du consolidé ne sont pas entières : on ne touche pas."""
    payload = build(AAPL)
    fractionnaires = [
        p for p in payload["series"] if p["short_volume"] != int(p["short_volume"])
    ]
    assert fractionnaires, "la fixture doit porter des volumes à virgule"
    p = point(payload, "2026-12-09")
    # La valeur de référence est celle que FINRA a servie, à l'unité près de
    # sa 6e décimale : 5 853 520,655614 sur la séance du 09/12.
    assert p["short_volume"] == pytest.approx(5853520.655614, abs=1e-6)
    assert "fractional_volumes" in payload["notes"]


def test_short_ratio_is_the_division_and_nothing_else():
    payload = build(AAPL)
    for p in payload["series"]:
        assert p["short_ratio"] == pytest.approx(
            round(p["short_volume"] / p["total_volume"], 6), abs=1e-9
        )
        assert 0.0 < p["short_ratio"] < 1.0


def test_a_total_of_zero_or_absent_gives_null_never_a_zero_ratio():
    """`null ≠ 0` : on ne divise pas par zéro et on n'invente pas de 0,0."""
    lignes = [
        {
            "tradeReportDate": "2026-12-09",
            "reportingFacilityCode": "NQTRF",
            "shortParQuantity": 100,
            "totalParQuantity": 0,
        },
        {
            "tradeReportDate": "2026-12-10",
            "reportingFacilityCode": "NQTRF",
            "shortParQuantity": 100,
        },
    ]
    payload = build(lignes)
    assert point(payload, "2026-12-09")["short_ratio"] is None
    assert point(payload, "2026-12-10")["short_ratio"] is None
    assert point(payload, "2026-12-10")["total_volume"] is None
    # Le volume short, lui, est bien servi : l'absence du dénominateur ne
    # retire pas le numérateur.
    assert point(payload, "2026-12-09")["short_volume"] == 100.0


def test_a_short_volume_of_zero_is_kept_as_a_real_zero():
    """Zéro n'est pas `None` : un short nul sur un total connu est un fait."""
    payload = build(
        [
            {
                "tradeReportDate": "2026-12-09",
                "reportingFacilityCode": "NQTRF",
                "shortParQuantity": 0,
                "totalParQuantity": 500,
            }
        ]
    )
    p = point(payload, "2026-12-09")
    assert p["short_volume"] == 0.0
    assert p["short_ratio"] == 0.0


def test_thanksgiving_is_a_named_gap_not_an_interpolated_point():
    """Le trou réel de la fixture : 26/11 absent, 27/11 (demi-séance) présent."""
    payload = build(AAPL)
    servis = [p["date"] for p in payload["series"]]
    assert "2026-11-26" not in servis
    assert "2026-11-27" in servis
    assert payload["coverage"]["gaps"] == ["2026-11-26"]
    # Aucun report, aucune interpolation : la série saute simplement le jour.
    assert servis == sorted(servis)


def test_rows_are_sorted_here_because_the_api_refuses_to_sort():
    """L'API rend 400 sur tout tri : l'ordre est notre responsabilité."""
    payload = build(list(reversed(AAPL)))
    dates = [p["date"] for p in payload["series"]]
    assert dates == sorted(dates)
    assert payload["latest"]["date"] == "2026-12-10"


def test_days_keeps_the_most_recent_sessions():
    payload = build(AAPL, sessions=4)
    servis = [p["date"] for p in payload["series"]]
    assert servis == ["2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09"][-4:] or len(
        servis
    ) == 4
    assert len(servis) == 4
    assert servis[-1] == "2026-12-10"
    assert payload["window"]["sessions_served"] == 4


def test_no_rows_is_named_never_a_zero():
    payload = build([])
    assert payload["status"] == "no_rows"
    assert payload["series"] == []
    assert payload["latest"] is None
    assert payload["coverage"]["gaps"] == []
    assert payload["coverage"]["newest_served"] is None


def test_the_truncated_depth_is_served_because_the_api_hides_it():
    """Demander trois ans rend un an : le payload doit le dire."""
    large = build(AAPL, start=date(2023, 1, 1))
    assert large["coverage"]["window_truncated"] is True
    assert large["coverage"]["api_window_days"] == 365
    assert large["coverage"]["oldest_available"] == "2025-12-11"
    court = build(AAPL, start=date(2026, 11, 1))
    assert court["coverage"]["window_truncated"] is False
    assert "août 2018" in large["coverage"]["archive_beyond_api"]


def test_data_age_is_served_so_the_freshness_is_visible():
    payload = build(AAPL)
    assert payload["coverage"]["data_age_days"] == 1  # 10/12 servi, 11/12 courant
    assert payload["latest"]["date"] == "2026-12-10"


def test_the_served_values_carry_no_verdict_word():
    """Cinquième vocabulaire interdit : aucun jugement ne sort d'ici.

    Le test porte sur ce qui est SERVI comme donnée — la série, le dernier
    point, le statut — et pas sur `notes`, dont le rôle est précisément de
    NIER ces mots (« ni un pari baissier ni une vente »). Chercher le mot
    partout ferait échouer l'avertissement qui existe pour l'écarter : c'est
    la même distinction que `quality_scores`, où le seuil publié est servi
    comme référence et le verdict reste interdit.
    """
    payload = build(AAPL)
    donnees = json.dumps(
        {
            "series": payload["series"],
            "latest": payload["latest"],
            "status": payload["status"],
            "window": payload["window"],
            "label": payload["label"],
        },
        ensure_ascii=False,
    ).lower()
    for mot in (
        "baissier",
        "haussier",
        "squeeze",
        "accumulation",
        "distribution",
        "breadth_up",
        "breadth_down",
        "extrême",
        "signal",
        "verdict",
    ):
        assert mot not in donnees, mot
    # Et l'avertissement, lui, doit bien être là.
    assert "ni un pari baissier" in payload["notes"]["no_verdict"]
    assert "aucun verdict" in payload["notes"]["no_verdict"]


def test_share_classes_take_finras_slash_and_nothing_else_moves():
    """D155 : ce jeu range Berkshire B sous `BRK/B` (`BRKB` rend 204), à la
    différence du short interest bimensuel. Seule la classe à tiret d'UNE
    lettre change ; le reste garde la conversion à sens unique."""
    assert rsd.to_finra_symbol("brk-b") == "BRK/B"
    assert rsd.to_finra_symbol("BF-B") == "BF/B"
    assert rsd.to_finra_symbol("aapl") == "AAPL"
    assert rsd.to_finra_symbol("BC-PC") == "BCPC"


def test_a_symbol_differing_only_by_case_is_never_summed_in():
    """Mesuré : le filtre de l'API ignore la casse, `BCPC` ramène aussi les
    lignes de `BCpC`, un autre titre (séance du 2026-12-11 : 51 284 servis
    contre 49 112 au consolidé)."""

    def row(symbol, short, total):
        return {
            "tradeReportDate": "2026-12-11",
            "securitiesInformationProcessorSymbolIdentifier": symbol,
            "reportingFacilityCode": "NQTRF",
            "shortParQuantity": short,
            "totalParQuantity": total,
        }

    payload = build(
        [row("BCPC", 49112.0, 76522.0), row("BCpC", 2172.0, 15271.0)],
        symbol="BCPC",
        finra_symbol="BCPC",
    )
    assert payload["latest"]["short_volume"] == 49112.0
    assert payload["latest"]["total_volume"] == 76522.0


def test_the_ttl_is_three_hours_and_not_a_day_like_its_two_neighbours():
    """La donnée change chaque séance, les deux autres familles FINRA non."""
    assert CACHE_TTL["reg_sho_daily"] == 10800
    assert CACHE_TTL["short_interest"] == 86400
    assert CACHE_TTL["off_exchange"] == 86400


def test_two_symbols_never_share_a_series():
    aapl = build(AAPL)
    rio = build(RIO, symbol="RIO", finra_symbol="RIO")
    assert rio["symbol"] == "RIO"
    assert len(rio["series"]) == 3
    assert aapl["latest"]["short_volume"] != rio["latest"]["short_volume"]


# --- client ------------------------------------------------------------------


class StubCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.sets: list[tuple[str, int]] = []

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value
        self.sets.append((key, ttl))

    @staticmethod
    def build_key(*parts: Any) -> str:
        return ":".join(
            str(p).upper() if isinstance(p, str) else str(p) for p in parts
        )


def _service(rows, cache=None):
    from app.services.finra import FinraService
    from app.services.rate_limiter import RateLimiter

    svc = FinraService(cache or StubCache(), limiter=RateLimiter(1_000_000))
    appels: list[dict[str, Any]] = []

    async def fake_query(dataset, payload):
        appels.append({"dataset": dataset, "payload": payload})
        return rows

    svc._query = fake_query  # type: ignore[method-assign]
    svc.appels = appels  # type: ignore[attr-defined]
    return svc


def test_client_filters_by_symbol_and_bounds_by_dates_never_sorts():
    import asyncio

    svc = _service(AAPL)
    out = asyncio.run(svc.get_reg_sho_daily("AAPL", sessions=30, today=TODAY))
    assert out["status"] == "ok"
    appel = svc.appels[0]  # type: ignore[attr-defined]
    assert appel["dataset"] == "regShoDaily"
    champ = appel["payload"]["compareFilters"][0]["fieldName"]
    assert champ == "securitiesInformationProcessorSymbolIdentifier"
    assert appel["payload"]["dateRangeFilters"][0]["fieldName"] == "tradeReportDate"
    # Aucun tri demandé : l'API le refuse en 400.
    assert "sortFields" not in appel["payload"]


def test_client_asks_for_more_calendar_days_than_sessions():
    """30 séances ≈ 42 jours civils : sans marge, un pont rognerait la fenêtre."""
    import asyncio

    svc = _service(AAPL)
    asyncio.run(svc.get_reg_sho_daily("AAPL", sessions=30, today=TODAY))
    debut = svc.appels[0]["payload"]["dateRangeFilters"][0]["startDate"]  # type: ignore[attr-defined]
    assert (TODAY - date.fromisoformat(debut)).days >= 42


def test_client_cache_key_carries_a_shape_version_and_the_window():
    import asyncio

    cache = StubCache()
    svc = _service(AAPL, cache)
    asyncio.run(svc.get_reg_sho_daily("AAPL", sessions=30, today=TODAY))
    cle, ttl = cache.sets[0]
    assert "REG_SHO_DAILY" in cle
    assert svc._REG_SHO_DAILY_CACHE_VERSION.upper() in cle
    assert "AAPL" in cle
    assert ttl == CACHE_TTL["reg_sho_daily"]
    # Deux fenêtres ne partagent jamais une entrée.
    asyncio.run(svc.get_reg_sho_daily("AAPL", sessions=5, today=TODAY))
    assert cache.sets[1][0] != cle


def test_client_days_is_clamped_to_the_measured_api_window():
    import asyncio

    svc = _service(AAPL)
    out = asyncio.run(svc.get_reg_sho_daily("AAPL", sessions=5000, today=TODAY))
    assert out["window"]["sessions_requested"] == rsd.MAX_SESSIONS == 252


def test_client_returns_none_when_finra_failed_but_a_204_is_data():
    import asyncio

    assert asyncio.run(_service(None).get_reg_sho_daily("AAPL", today=TODAY)) is None
    vide = asyncio.run(_service([]).get_reg_sho_daily("AAPL", today=TODAY))
    assert vide is not None and vide["status"] == "no_rows"


# --- route -------------------------------------------------------------------


class StubFinra:
    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[tuple[str, int]] = []

    async def get_reg_sho_daily(self, symbol, sessions=30, today=None):
        self.calls.append((symbol, sessions))
        if isinstance(self.payload, BaseException):
            raise self.payload
        return self.payload


def client(finra) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.finra = finra
    return TestClient(app)


PAYLOAD = build(AAPL)


def test_route_serves_the_envelope_and_forwards_days():
    finra = StubFinra(PAYLOAD)
    resp = client(finra).get("/api/v1/ticker/AAPL/short-volume", params={"sessions": 7})
    assert resp.status_code == 200
    body = resp.json()
    assert (body["source"], body["family"]) == ("finra", "reg_sho_daily")
    assert finra.calls == [("AAPL", 7)]
    assert body["data"]["latest"]["date"] == "2026-12-10"


def test_route_rejects_a_non_us_symbol_with_its_own_reason():
    resp = client(StubFinra(PAYLOAD)).get("/api/v1/ticker/AIXA.DE/short-volume")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"
    # La raison ne doit PAS invoquer la couverture SEC : autre régulateur.
    assert "SEC" not in body["detail"]
    assert "FINRA" in body["detail"] or "séparateur" in body["detail"]


def test_route_degrades_to_source_none_when_finra_is_silent():
    resp = client(StubFinra(None)).get("/api/v1/ticker/AAPL/short-volume")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "none"
    assert body["data"]["series"] == []
    assert body["data"]["label"] == rsd.LABEL


def test_route_refuses_days_out_of_bounds_before_any_call():
    finra = StubFinra(PAYLOAD)
    c = client(finra)
    assert c.get("/api/v1/ticker/AAPL/short-volume", params={"sessions": 0}).status_code == 422
    assert (
        c.get("/api/v1/ticker/AAPL/short-volume", params={"sessions": 253}).status_code == 422
    )
    assert finra.calls == []


def test_route_serves_a_dash_share_class():
    finra = StubFinra(PAYLOAD)
    resp = client(finra).get("/api/v1/ticker/BRK-B/short-volume")
    assert resp.status_code == 200
    assert finra.calls == [("BRK-B", 30)]


def test_the_mcp_tool_asks_the_route_for_the_requested_sessions(monkeypatch):
    """D156 : l'outil envoyait `days`, que la route ignorait : 30 séances pour 5."""
    finra = StubFinra(PAYLOAD)
    monkeypatch.setattr(
        mcp_tools_ticker, "relay_get",
        partial(mcp_server.relay_get, app=client(finra).app),
    )

    asyncio.run(
        mcp_server.build_server().call_tool(
            "ticker_short_volume", {"symbol": "AAPL", "sessions": 5}
        )
    )

    assert finra.calls == [("AAPL", 5)]

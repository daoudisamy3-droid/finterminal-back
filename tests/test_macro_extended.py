"""Macro étendue : registre FRED, groupes, liquidité nette, courbe, calendrier.

Hors réseau : le client FRED réel sur un `httpx.MockTransport` qui rejoue des
observations RÉELLES, figées par `python -m scripts.extract_macro_extended_fixtures`
(export FRED sans clé, 2026-09-17). Le calendrier rejoue des dates mesurées sur
le calendrier public FRED, dans la forme documentée de l'API (aucune clé FRED
sur le poste : la réponse de l'API n'a pas pu être capturée).
"""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import fred as fred_module
from app.services import macro_extended as mx
from app.services.fred import FredClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "macro_extended"
with gzip.open(FIXTURES / "fred_observations.json.gz", "rt", encoding="utf-8") as fh:
    FRED_FIXTURE: dict[str, list[list[str]]] = json.load(fh)["series"]
CALENDAR_FIXTURE: dict[str, Any] = json.loads(
    (FIXTURES / "fred_release_dates.json").read_text(encoding="utf-8")
)
TODAY = date(2026, 9, 17)


def run(coro):
    return asyncio.run(coro)


class MemoryCache(FakeCache):
    """Cache en mémoire : relit ce qu'il a écrit, note les TTL."""

    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


class FredReplay:
    """Rejoue l'API FRED depuis les fixtures, et compte les appels."""

    def __init__(self, fail: set[str] | None = None, calendar: dict | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.fail = fail or set()
        self.calendar = calendar or CALENDAR_FIXTURE

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        q = request.url.params
        if request.url.path.endswith("/releases/dates"):
            rows = self.calendar["release_dates"]
            offset = int(q.get("offset", 0))
            limit = int(q.get("limit", 1000))
            return httpx.Response(
                200,
                json={**self.calendar, "offset": offset, "limit": limit,
                      "release_dates": rows[offset: offset + limit]},
            )
        sid = q["series_id"]
        if sid in self.fail or sid not in FRED_FIXTURE:
            return httpx.Response(500, json={})
        rows = FRED_FIXTURE[sid]
        start = q.get("observation_start")
        end = q.get("observation_end")
        obs = [
            {"realtime_start": "2026-09-17", "realtime_end": "2026-09-17", "date": d, "value": v}
            for d, v in rows
            if (start is None or d >= start) and (end is None or d <= end)
        ]
        obs.sort(key=lambda o: o["date"], reverse=True)
        obs = obs[: int(q.get("limit", 100))]
        return httpx.Response(200, json={"units": "lin", "observations": obs})

    def series_requested(self) -> list[str]:
        return [
            r.url.params["series_id"]
            for r in self.requests
            if "series_id" in r.url.params
        ]


def make_client(replay: FredReplay, cache=None, api_key: str | None = "test") -> FredClient:
    client = FredClient(
        api_key=api_key,
        cache=cache or FakeCache(),
        limiter=RateLimiter(10_000, capacity=10_000),
    )
    attach_mock(client, replay)
    return client


def make_app(replay: FredReplay, cache=None, api_key: str | None = "test") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = cache or MemoryCache()
    app.state.fred = make_client(replay, cache=app.state.cache, api_key=api_key)
    app.state.ecb = None
    app.state.cftc = None
    return TestClient(app)


def history(series_id: str) -> list[tuple[date, float]]:
    return sorted(
        (date.fromisoformat(d), float(v)) for d, v in FRED_FIXTURE[series_id] if v != "."
    )


# --- Registre -----------------------------------------------------------------


def test_the_registry_serves_92_keys_and_keeps_the_14_historical_ones():
    # 74 -> 75 : `TERM_PREMIUM_10Y` (prime de terme Kim-Wright, R58-1).
    # 72 -> 74 : `CP` et `CPATAX` (profits des societes, BEA), ajoutees par le
    # chantier `sectors-and-discovery`. Elles sont le DENOMINATEUR du P/E du
    # marche servi par `/markets/valuation-history` : sans elles, un P/E qui
    # monte ne se distingue pas d'un benefice qui baisse.
    assert len(FredClient.CORE_SERIES) == 14
    assert len(mx.EXTENDED_SERIES) == 78  # +17 au lot Parallele P19 (famille EPU)
    assert len(FredClient.SERIES) == 92  # 75 + 17 (famille EPU, lot Parallele P19)
    for key, sid in FredClient.CORE_SERIES.items():
        assert FredClient.SERIES[key] == sid
    assert set(FredClient.LABELS) == set(FredClient.SERIES)


def test_every_series_id_is_registered_once():
    ids = list(FredClient.SERIES.values())
    assert len(ids) == len(set(ids))


def test_the_excluded_series_are_not_served():
    """USSLIND est arrêtée (2020-02), GDPNOW est une prévision, DFF un doublon."""
    ids = set(FredClient.SERIES.values())
    assert not ids & {"USSLIND", "GDPNOW", "DFF"}
    assert "USALOLITOAASTSAM" in ids and "EFFR" in ids


def test_every_group_key_has_metadata_and_every_extended_key_is_grouped():
    grouped = [k for keys in mx.GROUPS.values() for k in keys]
    assert len(grouped) == len(set(grouped)), "une clé dans deux groupes"
    assert set(mx.EXTENDED_SERIES) <= set(grouped)
    for key in grouped:
        spec = mx.spec_for(key)
        assert spec is not None, key
        assert FredClient.SERIES[key] == spec.series_id
        assert spec.frequency in mx.FREQUENCY_TTL_KEY
        assert spec.group in mx.GROUPS and key in mx.GROUPS[spec.group]


def test_units_are_the_measured_ones_for_the_liquidity_components():
    """Millions contre milliards : mesuré sur les fiches FRED."""
    assert mx.EXTENDED_SERIES["FED_BALANCE_SHEET"].unit == "millions_usd"
    assert mx.EXTENDED_SERIES["TGA_WEDNESDAY"].unit == "millions_usd"
    assert mx.EXTENDED_SERIES["RRP_ON"].unit == "billions_usd"
    assert mx.RRP_BILLIONS_TO_MILLIONS == 1000.0


def test_every_ice_series_carries_the_license_note():
    ice = [k for k, sid in FredClient.SERIES.items() if sid.startswith("BAML")]
    assert len(ice) == 6
    for key in ice:
        assert "3 ans" in FredClient.NOTES[key]


def test_the_ice_note_names_no_fixed_first_date():
    """D307 : la fenêtre de trois ans de la licence ICE GLISSE. Mesuré sur
    l'export FRED : premier point au 2023-09-18 le 2026-09-17, au 2023-12-31
    le 2026-12-30. Une date écrite dans la note se périme donc d'elle-même ;
    le vrai début est la plus ancienne date servie (`first_date` du détail)."""
    import re

    note = mx.ICE_LICENSE_NOTE
    assert re.search(r"\d{4}-\d{2}-\d{2}", note) is None
    assert "licence ICE" in note and "3 ans" in note
    assert "glisse" in note


def test_ttl_keys_follow_the_measured_frequency():
    assert CACHE_TTL["macro"] == 21600
    assert CACHE_TTL["macro_weekly"] == 43200
    assert CACHE_TTL["macro_monthly"] == 86400
    assert CACHE_TTL["macro_calendar"] == 43200
    for spec in mx.EXTENDED_SERIES.values():
        assert mx.ttl_key_for(spec) in CACHE_TTL
    assert mx.group_ttl_key("rates") == "macro"
    # `cycle` n'a aucune série quotidienne : ICSA et CCSA sont hebdomadaires.
    assert mx.group_ttl_key("cycle") == "macro_weekly"
    # `liquidity` en a une : RRPONTSYD.
    assert mx.group_ttl_key("liquidity") == "macro"


def test_group_ttl_is_the_fastest_member():
    for group, keys in mx.GROUPS.items():
        order = ["macro", "macro_weekly", "macro_monthly"]
        fastest = min((mx.ttl_key_for(mx.spec_for(k)) for k in keys), key=order.index)
        assert mx.group_ttl_key(group) == fastest


# --- Le tableau de bord historique ne bouge pas -----------------------------


def test_the_historical_dashboard_still_reads_only_its_14_series():
    """Le registre grossit, le payload historique non : pas de bump pour ça.

    `v3` vient d'ailleurs : `retail_sales` gagne `momentum_3m_vs_12m` (10b-1).
    """
    replay = FredReplay()
    client = make_client(replay)
    # Les 14 séries historiques ne sont pas toutes dans la fixture : peu
    # importe, c'est le NOMBRE d'appels et les clés servies qui comptent.
    data = run(client.get_macro_dashboard())
    assert set(data) == {k.lower() for k in FredClient.CORE_SERIES}
    assert len(replay.requests) == 14
    assert fred_module.DASHBOARD_CACHE_VERSION == "v3"


# --- Groupes --------------------------------------------------------------------


def test_every_group_is_served_ok_from_the_real_fixtures():
    replay = FredReplay()
    client = make_client(replay)
    for group in mx.GROUP_IDS:
        payload = run(client.get_extended_group(group))
        assert payload["status"] == "ok", (group, [k for k, v in payload["indicators"].items() if v is None])
        assert payload["label"] == mx.GROUP_LABELS[group]


def test_cycle_serves_the_momentum_of_payrolls_and_production_only():
    """10b-1 : l'élan se calcule sur le `history_12mo` servi, rien d'autre."""
    client = make_client(FredReplay())
    ind = run(client.get_extended_group("cycle"))["indicators"]
    payrolls = ind["nonfarm_payrolls"]["momentum_3m_vs_12m"]
    assert payrolls["unavailable_reason"] is None
    assert payrolls["window_end"] == ind["nonfarm_payrolls"]["date"]
    levels = [p["value"] for p in ind["nonfarm_payrolls"]["history_12mo"]]
    assert len(levels) == 13
    assert payrolls["level_avg_3m"] == pytest.approx(sum(levels[-3:]) / 3)
    assert payrolls["level_avg_12m"] == pytest.approx(sum(levels[-12:]) / 12)
    assert ind["industrial_production"]["momentum_3m_vs_12m"]["unavailable_reason"] is None
    # Une série mensuelle hors des trois mesurées ne le porte pas.
    assert "momentum_3m_vs_12m" not in ind["job_openings"]
    assert "momentum_3m_vs_12m" not in ind["sahm_rule"]


def test_a_cold_full_load_costs_66_calls_and_a_warm_one_none():
    """61 séries étendues + 5 historiques partagées avec le tableau de bord.

    65 -> 66 avec `TERM_PREMIUM_10Y` (R58-1). 63 -> 65 avec le groupe `profits` (`CP`, `CPATAX`). Le chiffre monte
    volontairement : un groupe est l'unite de CHARGEMENT, et c'est justement
    parce qu'un chargement complet coute cher que le front charge groupe par
    groupe et que l'outil MCP exige 1 a 3 groupes.
    """
    replay = FredReplay()
    tc = make_app(replay)
    first = tc.get("/api/v1/macro/us/extended")
    assert first.status_code == 200
    # 83 et non 66 : les 17 series de la famille EPU (lot Parallele P19) entrent
    # dans le budget a froid. Elles sont rangees en DEUX groupes pour cette
    # raison meme -- six appels pour les indices d'ensemble, onze pour le detail
    # par sujet -- parce qu'un groupe est l'unite de CHARGEMENT.
    assert len(replay.requests) == 83
    assert len(set(replay.series_requested())) == 83
    assert first.json()["cached"] is False

    second = tc.get("/api/v1/macro/us/extended")
    assert len(replay.requests) == 83
    assert second.json()["cached"] is True
    assert second.json()["data"] == first.json()["data"]


def test_series_shared_with_the_historical_dashboard_share_the_cache_entry():
    """DGS10 lu par le groupe `rates` n'est pas relu par le tableau de bord."""
    cache = MemoryCache()
    replay = FredReplay()
    client = make_client(replay, cache=cache)
    run(client.get_extended_group("rates"))
    before = replay.series_requested().count("DGS10")
    run(client.get_series_history("DGS10"))
    assert replay.series_requested().count("DGS10") == before == 1


def test_series_are_cached_with_the_ttl_of_their_frequency():
    cache = MemoryCache()
    client = make_client(FredReplay(), cache=cache)
    run(client.get_extended_group("cycle"))
    by_id = {k.split(":")[3]: ttl for k, ttl in cache.ttls.items()}
    assert by_id["SAHMREALTIME"] == CACHE_TTL["macro_monthly"]
    assert by_id["ICSA"] == CACHE_TTL["macro_weekly"]


def test_the_full_payload_stays_under_the_mcp_ceiling():
    replay = FredReplay()
    tc = make_app(replay)
    body = tc.get("/api/v1/macro/us/extended").content
    assert len(body) < 200_000
    # Surveillance de la route HTTP, seule à pouvoir demander TOUS les groupes.
    # Mesuré au lot Parallèle P19 (dix groupes) : 163 669 octets, soit **82 %
    # du plafond**. La borne passe de 160 à 175 Ko sur cette mesure, et ce
    # n'est PAS un desserrage de budget : l'assertion suivante dit que le pire
    # cas que le MCP puisse réellement produire en est à 43 %. Si la route
    # complète s'approche encore du plafond, le levier est celui que ce dépôt a
    # déjà employé — **borner l'appelant** (`groups` obligatoire, 3 au plus côté
    # MCP) — jamais remonter le plafond.
    assert 60_000 < len(body) < 175_000

    # LE VRAI PIRE CAS, ET IL MANQUAIT. L'outil MCP EXIGE 1 à 3 groupes : « tous
    # les groupes » n'est pas un payload qu'un agent puisse demander. Les trois
    # plus lourds mesurés au P19 — `rates` 43 845 o, `credit` 25 116 o,
    # `uncertainty_topics` 17 366 o — pèsent **86 244 octets, 43 % du plafond**.
    # C'est cette marge-là qui protège l'agent d'un refus, pas celle du haut.
    trois = "rates,credit,uncertainty_topics"
    pire = tc.get("/api/v1/macro/us/extended", params={"groups": trois}).content
    assert len(pire) < 120_000


def test_daily_history_is_sampled_weekly_and_says_so():
    client = make_client(FredReplay())
    rates = run(client.get_extended_group("rates"))["indicators"]
    ten = rates["treasury_10y"]
    assert ten["history_sampling"] == "weekly_last"
    assert 50 <= len(ten["history_12mo"]) <= 54
    assert ten["history_12mo"][-1]["date"] == ten["date"]
    cycle = run(client.get_extended_group("cycle"))["indicators"]
    assert cycle["nonfarm_payrolls"]["history_sampling"] == "native"


def test_rates_have_no_percent_change_and_levels_do():
    client = make_client(FredReplay())
    credit = run(client.get_extended_group("credit"))["indicators"]
    assert credit["ig_oas"]["change_1y_pct"] is None
    assert credit["ig_oas"]["change_1y_abs"] is not None
    commodities = run(client.get_extended_group("commodities"))["indicators"]
    assert commodities["wti_spot"]["change_1y_pct"] is not None


def test_indicators_carry_series_id_label_unit_frequency_and_note():
    client = make_client(FredReplay())
    credit = run(client.get_extended_group("credit"))["indicators"]
    hy = credit["high_yield_spread"]
    assert hy["series_id"] == "BAMLH0A0HYM2"
    assert hy["label"] == FredClient.LABELS["HIGH_YIELD_SPREAD"]
    # D300 : un ECART, donc des POINTS. `HIGH_YIELD_SPREAD` vit dans le SECOND
    # registre (`CORE_IN_GROUPS`) avec un libelle vide : c'est pour cela qu'un
    # balayage par mot-cle sur le premier registre l'avait manquee.
    assert hy["unit"] == "percentage_points" and hy["frequency"] == "daily"
    assert "licence ICE" in hy["note"]
    assert "note" not in credit["moodys_baa"]


def test_the_term_premium_is_served_as_a_model_estimate_with_its_measured_gap():
    """R58-1 : une estimation de modèle, jamais présentée comme un prix observé."""
    client = make_client(FredReplay())
    rates = run(client.get_extended_group("rates"))["indicators"]
    tp = rates["term_premium_10y"]
    assert tp["series_id"] == "THREEFYTP10"
    # D300 : une PRIME DE TERME est le rendement ajuste moins le rendement
    # neutre au risque, donc des points. D300 ne la nommait pas.
    assert tp["unit"] == "percentage_points" and tp["frequency"] == "daily"
    assert tp["value"] is not None
    assert "non observable sur le marché" in tp["note"]
    assert "79,11 %" in tp["note"] and "100 %" in tp["note"]
    # D21 : C4 de R58-0 compare le 10 ans AJUSTÉ par le modèle (`THREEFY10`) à
    # `DGS10`, pas la prime (0,99 % contre 5,15 % au 2026-11-13). La note doit
    # nommer la série mesurée et ne jamais rapprocher la prime du 10 ans observé.
    assert "THREEFY10" in tp["note"]
    assert "Elle suit le rendement" not in tp["note"]
    # Un taux : variation en points, jamais en pourcentage d'un pourcentage.
    assert tp["change_1y_pct"] is None and tp["change_1y_abs"] is not None


def test_a_failing_series_degrades_the_group_to_partial():
    client = make_client(FredReplay(fail={"VIXCLS"}))
    stress = run(client.get_extended_group("stress"))
    assert stress["status"] == "partial"
    assert stress["indicators"]["vix"] is None
    assert stress["indicators"]["nfci"] is not None


def test_an_unavailable_group_is_not_cached():
    cache = MemoryCache()
    replay = FredReplay(fail={"NFCI", "ANFCI", "STLFSI4", "VIXCLS"})
    tc = make_app(replay, cache=cache)
    body = tc.get("/api/v1/macro/us/extended?groups=stress").json()
    assert body["source"] == "none"
    assert body["data"]["stress"]["status"] == "unavailable"
    assert not [k for k in cache.store if "EXTENDED" in k]


def test_without_a_fred_key_every_group_is_unavailable_and_nothing_is_called():
    replay = FredReplay()
    tc = make_app(replay, api_key=None)
    body = tc.get("/api/v1/macro/us/extended").json()
    assert body["source"] == "none"
    assert set(body["data"]) == set(mx.GROUP_IDS)
    for group in body["data"].values():
        assert group["status"] == "unavailable"
        assert group["unavailable_reason"] == "fred_key_missing"
    assert replay.requests == []


def test_groups_filter_is_validated_before_any_call():
    replay = FredReplay()
    tc = make_app(replay)
    assert tc.get("/api/v1/macro/us/extended?groups=credit,bogus").status_code == 422
    assert replay.requests == []
    body = tc.get("/api/v1/macro/us/extended?groups=CREDIT, stress,credit").json()
    assert list(body["data"]) == ["credit", "stress"]


def test_group_cache_key_carries_a_version():
    cache = MemoryCache()
    tc = make_app(FredReplay(), cache=cache)
    tc.get("/api/v1/macro/us/extended?groups=stress")
    assert "fred:EXTENDED:V2:STRESS" in cache.store
    # D300 : bumpe parce que onze etiquettes d'unite changent DANS un payload
    # cache -- la valeur ne bouge pas, le contenu servi si.
    assert fred_module.EXTENDED_CACHE_VERSION == "v2"


# --- Liquidité nette -----------------------------------------------------------


def test_net_liquidity_subtracts_aligned_wednesdays_in_millions():
    walcl, tga, rrp = history("WALCL"), history("WDTGAL"), history("RRPONTSYD")
    client = make_client(FredReplay())
    liquidity = run(client.get_extended_group("liquidity"))["indicators"]
    net = liquidity["net_liquidity"]
    d = date.fromisoformat(net["date"])
    assert d.weekday() == 2
    expected = dict(walcl)[d] - dict(tga)[d] - dict(rrp)[d] * 1000
    assert net["value"] == pytest.approx(expected)
    assert net["unit"] == "millions_usd"
    assert net["components"]["rrp"] == pytest.approx(dict(rrp)[d] * 1000)
    assert net["component_series"] == {"balance_sheet": "WALCL", "tga": "WDTGAL", "rrp": "RRPONTSYD"}
    # Mesuré le 2026-09-17 : 6 740 619 - 843 705 - 432 = 5 896 482 M$.
    assert net["date"] == "2026-09-09"
    assert net["components"]["rrp"] == pytest.approx(432.0)
    assert net["value"] == pytest.approx(5_896_482.0)


def test_net_liquidity_never_uses_the_weekly_average_tga():
    """WTREGEN (moyenne de semaine) donnerait 5 856 852 M$ au 2026-09-09, 39,6 Md$ de moins."""
    assert "WTREGEN" not in mx.NET_LIQUIDITY_SERIES.values()
    client = make_client(FredReplay(fail={"WDTGAL"}))
    liquidity = run(client.get_extended_group("liquidity"))["indicators"]
    assert liquidity["tga_weekly_avg"] is not None
    assert liquidity["net_liquidity"] is None


def test_a_wednesday_without_rrp_is_skipped_not_carried_forward():
    wed1, wed2 = date(2024, 12, 18), date(2024, 12, 25)
    points, skipped = mx.compute_net_liquidity(
        [(wed1, 100.0), (wed2, 110.0)],
        [(wed1, 10.0), (wed2, 10.0)],
        [(wed1, 0.005), (date(2024, 12, 24), 0.007)],  # rien le 25 (férié)
    )
    assert [p["date"] for p in points] == ["2024-12-18"]
    assert skipped == ["2024-12-25"]
    assert points[0]["value"] == pytest.approx(100 - 10 - 5)


def test_forgetting_the_unit_conversion_would_be_off_by_trillions():
    """Le cas mesuré du 2023-01-04 : 2 229,542 Md$ d'ON RRP."""
    d = date(2023, 1, 4)
    points, _ = mx.compute_net_liquidity(
        [(d, 8_507_429.0)], [(d, 379_620.0)], [(d, 2229.542)]
    )
    assert points[0]["value"] == pytest.approx(5_898_267.0)
    assert 8_507_429.0 - 379_620.0 - 2229.542 - points[0]["value"] > 2e6


def test_net_liquidity_route_bounds_its_start():
    replay = FredReplay()
    tc = make_app(replay)
    assert tc.get("/api/v1/macro/us/net-liquidity?observation_start=2013-12-31").status_code == 422
    future = (date.today() + timedelta(days=3)).isoformat()
    assert tc.get(f"/api/v1/macro/us/net-liquidity?observation_start={future}").status_code == 422
    assert replay.requests == []


def test_net_liquidity_route_serves_the_long_series():
    replay = FredReplay()
    tc = make_app(replay)
    body = tc.get("/api/v1/macro/us/net-liquidity?observation_start=2025-01-01").json()
    assert body["source"] == "fred"
    data = body["data"]
    assert data["count"] == len(data["points"]) > 50
    assert all(date.fromisoformat(p["date"]).weekday() == 2 for p in data["points"])
    assert {r.url.params["observation_start"] for r in replay.requests} == {"2025-01-01"}
    assert len(replay.requests) == 3


def test_net_liquidity_without_key_calls_nothing():
    replay = FredReplay()
    body = make_app(replay, api_key=None).get("/api/v1/macro/us/net-liquidity").json()
    assert body["source"] == "none" and body["unavailable_reason"] == "fred_key_missing"
    assert replay.requests == []


# --- Courbe --------------------------------------------------------------------


def test_the_curve_is_read_at_one_aligned_session():
    client = make_client(FredReplay())
    curve = run(client.get_curve())
    now = curve["curves"]["as_of"]
    assert curve["as_of"] == history("DGS10")[-1][0].isoformat() == "2026-09-15"
    assert [p["tenor"] for p in now["nominal"]] == [t for t, _, _ in mx.CURVE_TENORS]
    assert now["missing_tenors"] == []
    # Valeurs mesurées le 2026-09-15.
    values = {p["tenor"]: p["value"] for p in now["nominal"]}
    assert values["1M"] == 3.93 and values["10Y"] == 5.00 and values["30Y"] == 5.36
    assert curve["spreads"]["10Y_3M"] == pytest.approx(5.00 - 4.11)
    assert {p["tenor"] for p in now["real"]} == {"5Y", "10Y", "30Y"}


def test_the_comparison_curves_are_one_month_and_one_year_back():
    client = make_client(FredReplay())
    curve = run(client.get_curve())
    m1 = curve["curves"]["1m_ago"]
    y1 = curve["curves"]["1y_ago"]
    assert m1["target_date"] == "2026-08-15" and m1["date"] <= "2026-08-15"
    assert y1["target_date"] == "2025-09-15" and y1["date"] <= "2025-09-15"
    dgs10 = dict(history("DGS10"))
    assert {p["tenor"]: p["value"] for p in y1["nominal"]}["10Y"] == dgs10[date.fromisoformat(y1["date"])]


def test_a_tenor_missing_on_the_session_is_null_and_named():
    hist = {
        "TREASURY_10Y": [(date(2026, 9, 14), 4.9), (date(2026, 9, 15), 5.0)],
        "TREASURY_2Y": [(date(2026, 9, 14), 4.6)],  # rien le 15
    }
    curve = mx.build_curve(hist)
    now = curve["curves"]["as_of"]
    assert now["date"] == "2026-09-15"
    assert {p["tenor"]: p["value"] for p in now["nominal"]}["2Y"] is None
    assert "2Y" in now["missing_tenors"]
    assert curve["spreads"]["10Y_2Y"] is None


def test_a_dated_curve_asks_fred_for_a_bounded_window():
    replay = FredReplay()
    client = make_client(replay)
    curve = run(client.get_curve(date(2026, 3, 13)))
    assert curve["as_of"] == "2026-03-13"
    assert curve["requested_date"] == "2026-03-13"
    params = {(r.url.params["observation_start"], r.url.params["observation_end"]) for r in replay.requests}
    assert params == {("2025-02-13", "2026-03-13")}
    assert len(replay.requests) == 14


def test_the_curve_route_validates_its_date():
    replay = FredReplay()
    tc = make_app(replay)
    future = (date.today() + timedelta(days=2)).isoformat()
    assert tc.get(f"/api/v1/macro/us/curve?date={future}").status_code == 422
    assert tc.get("/api/v1/macro/us/curve?date=1950-01-01").status_code == 422
    assert tc.get("/api/v1/macro/us/curve?date=nope").status_code == 422
    assert replay.requests == []


def test_the_default_curve_reuses_the_rates_group_cache():
    cache = MemoryCache()
    replay = FredReplay()
    tc = make_app(replay, cache=cache)
    tc.get("/api/v1/macro/us/extended?groups=rates,real_rates")
    before = len(replay.requests)
    body = tc.get("/api/v1/macro/us/curve").json()
    assert body["source"] == "fred"
    assert len(replay.requests) == before
    assert tc.get("/api/v1/macro/us/curve").json()["cached"] is True


# --- Calendrier ----------------------------------------------------------------


def test_the_calendar_keeps_only_tracked_releases_in_order():
    rows = CALENDAR_FIXTURE["release_dates"]
    out = mx.build_calendar(rows, TODAY, TODAY + timedelta(days=30), TODAY)
    ids = {r["release_id"] for r in out}
    assert 101 not in ids and 18 not in ids
    assert [r["date"] for r in out] == sorted(r["date"] for r in out)
    cpi = [r for r in out if r["key"] == "CPI"]
    assert [r["date"] for r in cpi] == ["2026-10-14"]
    assert cpi[0]["days_ahead"] == 27
    first = out[0]
    assert first["date"] == "2026-09-17" and first["days_ahead"] == 0


def test_the_fomc_press_release_is_not_tracked():
    """Mesuré : elle apparaît chaque jour du calendrier FRED."""
    assert 101 not in mx.TRACKED_RELEASES
    daily = [r for r in CALENDAR_FIXTURE["release_dates"] if r["release_id"] == 101]
    assert len(daily) > 60


def test_the_calendar_request_asks_for_future_dates():
    replay = FredReplay()
    client = make_client(replay)
    raw = run(client.get_release_dates(TODAY, TODAY + timedelta(days=30)))
    q = replay.requests[0].url.params
    assert q["include_release_dates_with_no_data"] == "true"
    assert q["realtime_start"] == "2026-09-17"
    assert q["realtime_end"] == "2026-10-17"
    assert q["sort_order"] == "asc" and q["order_by"] == "release_date"
    assert raw["truncated"] is False and len(raw["rows"]) == raw["count"]


def test_the_calendar_paginates_and_says_when_it_stops():
    rows = [{"release_id": 18, "release_name": "H.15", "date": "2026-10-01"}] * 3500
    big = {**CALENDAR_FIXTURE, "count": len(rows), "release_dates": rows}
    replay = FredReplay(calendar=big)
    raw = run(make_client(replay).get_release_dates(TODAY, TODAY + timedelta(days=90)))
    assert len(replay.requests) == 3
    assert [int(r.url.params["offset"]) for r in replay.requests] == [0, 1000, 2000]
    assert raw["truncated"] is True and len(raw["rows"]) == 3000


def test_the_calendar_route_validates_days_and_degrades():
    replay = FredReplay()
    tc = make_app(replay)
    assert tc.get("/api/v1/macro/us/calendar?days=0").status_code == 422
    assert tc.get("/api/v1/macro/us/calendar?days=91").status_code == 422
    body = tc.get("/api/v1/macro/us/calendar?days=90").json()
    assert body["source"] == "fred"
    assert len(body["data"]["tracked"]) == len(mx.TRACKED_RELEASES)
    assert "truncated" in body["data"]
    nokey = make_app(FredReplay(), api_key=None).get("/api/v1/macro/us/calendar").json()
    assert nokey["source"] == "none" and nokey["data"]["releases"] == []


def test_a_fred_outage_on_the_calendar_is_a_none_not_a_500():
    def down(request):
        return httpx.Response(503)

    client = FredClient(api_key="k", cache=FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(client, down)
    assert run(client.get_release_dates(TODAY, TODAY + timedelta(days=5))) is None


# --- `/series` ------------------------------------------------------------------


def test_series_route_serves_extended_keys_with_their_metadata():
    replay = FredReplay()
    tc = make_app(replay)
    body = tc.get("/api/v1/macro/us/series/rrp_on").json()
    assert body["series_id"] == "RRPONTSYD"
    assert body["unit"] == "billions_usd" and body["frequency"] == "daily"
    assert body["note"] is None
    oas = tc.get("/api/v1/macro/us/series/IG_OAS").json()
    assert "licence ICE" in oas["note"]
    hy = tc.get("/api/v1/macro/us/series/HIGH_YIELD_SPREAD").json()
    assert "licence ICE" in hy["note"] and hy["unit"] == "percentage_points"
    cpi = tc.get("/api/v1/macro/us/series/CPI").json()
    assert cpi["unit"] is None and cpi["note"] is None

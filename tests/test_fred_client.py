"""Tests du client FRED (httpx mocké), dont le cas value='.'."""

import asyncio
from datetime import date

import httpx
import pytest

from app import config
from app.services.fred import (
    DASHBOARD_CACHE_VERSION,
    FRED_LIMITER,
    FredClient,
    FredParameterError,
)
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock


def _free_limiter() -> RateLimiter:
    """Budget neutralisé : la suite ne doit jamais dormir sur le limiteur."""
    return RateLimiter(10_000, capacity=10_000)


def _client(handler, cache=None, limiter=None) -> FredClient:
    c = FredClient(
        api_key="test",
        cache=cache or FakeCache(),
        limiter=limiter or _free_limiter(),
    )
    attach_mock(c, handler)
    return c


class RecordingCache(FakeCache):
    """Cache factice qui note les clés écrites (et ne relit rien)."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    async def set(self, key, value, ttl):
        self.keys.append(key)


def _run(coro):
    return asyncio.run(coro)


def test_get_series_observations_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"observations": [{"date": "2026-05-01", "value": "5.25"}]},
        )

    c = _client(handler)
    data = _run(c.get_series_observations("FEDFUNDS"))
    assert data["observations"][0]["value"] == "5.25"


def test_get_series_latest_skips_missing_dot():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "observations": [
                    {"date": "2026-05-03", "value": "."},
                    {"date": "2026-05-02", "value": "."},
                    {"date": "2026-05-01", "value": "5.25"},
                ]
            },
        )

    c = _client(handler)
    latest = _run(c.get_series_latest("FEDFUNDS"))
    assert latest == {"value": 5.25, "date": "2026-05-01"}


def test_get_series_latest_all_missing_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"observations": [{"date": "x", "value": "."}]})

    c = _client(handler)
    assert _run(c.get_series_latest("DGS10")) is None


def test_macro_dashboard_partial_failure():
    # FEDFUNDS retourne plusieurs obs valides, les autres séries n'ont que des '.'
    fedfunds_payload = {
        "observations": [
            {"date": "2026-05-01", "value": "5.25"},
            {"date": "2025-11-01", "value": "5.10"},
            {"date": "2025-05-01", "value": "4.50"},
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        series = request.url.params.get("series_id")
        if series == "FEDFUNDS":
            return httpx.Response(200, json=fedfunds_payload)
        return httpx.Response(200, json={"observations": [{"date": "x", "value": "."}]})

    c = _client(handler)
    dash = _run(c.get_macro_dashboard())
    assert dash["treasury_10y"] is None
    enriched = dash["fed_funds_rate"]
    assert enriched is not None
    assert enriched["value"] == 5.25
    assert enriched["date"] == "2026-05-01"
    # FED_FUNDS_RATE est rate-like
    assert enriched["change_1y_pct"] is None
    # value_1y_ago doit retomber sur 4.50 (mai 2025)
    assert enriched["value_1y_ago"] == 4.50
    assert enriched["change_1y_abs"] == pytest.approx(0.75)


def test_http_error_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={})

    c = _client(handler)
    assert _run(c.get_series_observations("FEDFUNDS")) is None


def test_parse_value():
    assert FredClient._parse_value(".") is None
    assert FredClient._parse_value("") is None
    assert FredClient._parse_value(None) is None
    assert FredClient._parse_value("3.14") == 3.14


# --- Historique long : paramètres transmis, défauts inchangés ----------------


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200, json={"observations": [{"date": "2026-05-01", "value": "5.25"}]}
    )


def test_without_history_params_the_request_is_exactly_the_old_one():
    """Défaut inchangé : aucun paramètre d'historique ne part s'il n'est pas demandé."""
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return _ok(request)

    _run(_client(handler).get_series_observations("DGS10", limit=120))
    assert set(seen[0].url.params.keys()) == {
        "series_id", "sort_order", "limit", "api_key", "file_type",
    }
    assert seen[0].url.params["sort_order"] == "desc"
    assert seen[0].url.params["limit"] == "120"


def test_history_params_are_forwarded_to_fred():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return _ok(request)

    _run(
        _client(handler).get_series_observations(
            "CPIAUCSL",
            limit=100_000,
            observation_start=date(2000, 1, 1),
            observation_end=date(2020, 12, 31),
            units="pc1",
            frequency="q",
            aggregation_method="eop",
        )
    )
    params = seen[0].url.params
    assert params["observation_start"] == "2000-01-01"
    assert params["observation_end"] == "2020-12-31"
    assert params["units"] == "pc1"
    assert params["frequency"] == "q"
    assert params["aggregation_method"] == "eop"
    assert params["limit"] == "100000"


def test_the_cache_key_carries_every_history_param_and_a_version():
    """Deux transformations d'une même série ne partagent jamais une entrée."""
    cache = RecordingCache()
    c = _client(_ok, cache=cache)
    _run(c.get_series_observations("CPIAUCSL", limit=24))
    _run(c.get_series_observations("CPIAUCSL", limit=24, units="pc1"))
    _run(
        c.get_series_observations(
            "CPIAUCSL", limit=24, observation_start=date(2000, 1, 1)
        )
    )
    _run(
        c.get_series_observations(
            "CPIAUCSL", limit=24, frequency="a", aggregation_method="avg"
        )
    )
    assert len(set(cache.keys)) == 4
    assert all(k.startswith("fred:OBSERVATIONS:V2:CPIAUCSL:24:") for k in cache.keys)
    assert "PC1" in cache.keys[1]
    assert "2000-01-01" in cache.keys[2]


def test_a_fred_400_on_a_parameter_is_raised_not_swallowed():
    """Une combinaison refusée par FRED est une erreur d'appelant, pas une panne."""

    def handler(request):
        return httpx.Response(
            400,
            json={
                "error_code": 400,
                "error_message": (
                    "Bad Request.  The value for variable frequency is not recognized."
                ),
            },
        )

    with pytest.raises(FredParameterError) as exc:
        _run(_client(handler).get_series_observations("CPIAUCSL", frequency="d"))
    # Espaces doubles de FRED normalisés.
    assert exc.value.message == (
        "Bad Request. The value for variable frequency is not recognized."
    )


def test_a_fred_400_on_the_api_key_stays_an_outage():
    """Mesuré le 2026-09-16 : une clé invalide sort aussi en 400 chez FRED."""

    def handler(request):
        return httpx.Response(
            400,
            json={
                "error_code": 400,
                "error_message": (
                    "Bad Request.  The value for variable api_key is not a 32 "
                    "character alpha-numeric lower-case string."
                ),
            },
        )

    assert _run(_client(handler).get_series_observations("DGS10")) is None


def test_a_bare_400_stays_an_outage():
    assert _run(
        _client(lambda r: httpx.Response(400, text="oops")).get_series_observations(
            "DGS10"
        )
    ) is None


def test_every_fetch_goes_through_the_limiter():
    class CountingLimiter:
        def __init__(self):
            self.calls = 0

        async def acquire(self):
            self.calls += 1

    limiter = CountingLimiter()
    _run(_client(_ok, limiter=limiter).get_series_observations("DGS10"))
    assert limiter.calls == 1


def test_the_production_budget_stays_under_120_requests_per_minute():
    """Pire cas GCRA sur 60 s : la rafale plus le débit nominal."""
    worst_case = config.FRED_RATE_BURST + config.FRED_RATE_LIMIT_PER_SEC * 60
    assert worst_case <= 120
    assert FRED_LIMITER.rate_per_sec == config.FRED_RATE_LIMIT_PER_SEC
    assert FRED_LIMITER.capacity == config.FRED_RATE_BURST
    # Les 14 séries du tableau de bord historique partent à froid sans
    # attente. Le registre complet (72 clés) ne tient PAS dans la rafale, et
    # c'est assumé : la macro étendue se charge par groupe, le plus gros en
    # compte 18 (`docs/macro-extended.md`).
    assert config.FRED_RATE_BURST >= len(FredClient.CORE_SERIES)
    assert len(FredClient.CORE_SERIES) == 14


def test_the_docstring_no_longer_claims_ten_requests_per_second():
    import app.services.fred as module

    doc = module.__doc__ or ""
    assert "120 requêtes par minute" in doc
    assert "~10 req/sec" not in doc


# --- Libellés -----------------------------------------------------------------


def test_every_series_has_a_served_label():
    assert set(FredClient.LABELS) == set(FredClient.SERIES)


def test_dxy_is_labelled_as_the_fed_broad_index_not_ice_dxy():
    """`DTWEXBGS` est l'indice dollar large de la Fed, pas l'ICE DXY."""
    assert FredClient.SERIES["DXY"] == "DTWEXBGS"
    label = FredClient.LABELS["DXY"]
    assert "large" in label
    assert "pas l'ICE DXY" in label


def test_dashboard_entries_carry_label_and_series_id():
    payload = {
        "observations": [
            {"date": "2026-05-01", "value": "120.5"},
            {"date": "2025-05-01", "value": "118.0"},
        ]
    }
    c = _client(lambda r: httpx.Response(200, json=payload))
    dash = _run(c.get_macro_dashboard())
    assert dash["dxy"]["series_id"] == "DTWEXBGS"
    assert dash["dxy"]["label"] == FredClient.LABELS["DXY"]
    assert dash["cpi"]["series_id"] == "CPIAUCSL"


def test_the_dashboard_cache_version_was_bumped():
    """`v2` : chaque indicateur a gagné `label` et `series_id`. `v3` :
    `retail_sales` gagne `momentum_3m_vs_12m` (10b-1) ; sans bump, le tableau
    caché le servirait sans l'élan jusqu'à six heures après le déploiement."""
    assert DASHBOARD_CACHE_VERSION == "v3"


def test_dashboard_serves_the_momentum_of_retail_sales_only():
    """10b-1 : `RSAFS` est la seule des trois séries de l'élan au tableau de bord."""
    levels = [700_000.0 + 1_000 * k for k in range(13)]
    payload = {
        "observations": [
            {"date": date(2025 + (9 + k) // 12, (9 + k) % 12 + 1, 1).isoformat(), "value": str(v)}
            for k, v in enumerate(levels)
        ]
    }
    c = _client(lambda r: httpx.Response(200, json=payload))
    dash = _run(c.get_macro_dashboard())
    momentum = dash["retail_sales"]["momentum_3m_vs_12m"]
    assert momentum["window_start"] == "2025-10-01"
    assert momentum["window_end"] == "2026-10-01"
    assert momentum["level_avg_3m"] == pytest.approx(sum(levels[-3:]) / 3)
    assert "dollars courants" in momentum["note"]
    assert "momentum_3m_vs_12m" not in dash["cpi"]
    assert "momentum_3m_vs_12m" not in dash["m2"]

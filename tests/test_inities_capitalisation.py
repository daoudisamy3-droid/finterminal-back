"""D102 — le dénominateur des ventes d'initiés dit sa source et sa date.

Mesure : `docs/phase0/inities-capitalisation.md`. FMP ne date pas sa
capitalisation ; yfinance sert le cours daté dans la même réponse.
"""

import asyncio

from app.routes.ticker import _resolve_market_cap
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter


class _Fmp:
    def __init__(self, profile):
        self.profile = profile

    async def get_profile(self, symbol):
        if isinstance(self.profile, Exception):
            raise self.profile
        return self.profile


class _Yf:
    def __init__(self, info):
        self.info = info

    async def get_info(self, symbol):
        if isinstance(self.info, Exception):
            raise self.info
        return self.info


def _resolve(fmp, yf):
    return asyncio.run(_resolve_market_cap("NAVN", _Fmp(fmp), _Yf(yf)))


def test_fmp_est_nomme_et_sans_date():
    cap, provenance = _resolve([{"marketCap": 7_293_684_595}], RuntimeError())
    assert cap == 7_293_684_595.0
    assert provenance == {
        "market_cap_source": "fmp_profile",
        "market_cap_as_of": None,
        "market_cap_as_of_unavailable_reason": "source_gives_no_date",
    }


def test_le_repli_yfinance_est_date_par_le_cours_de_la_meme_reponse():
    cap, provenance = _resolve(
        RuntimeError(), {"marketCap": 7_742_003_712, "regularMarketTime": 1796418000}
    )
    assert cap == 7_742_003_712.0
    assert provenance == {
        "market_cap_source": "yfinance_info",
        "market_cap_as_of": "2026-12-04T21:00:00+00:00",
        "market_cap_as_of_unavailable_reason": None,
    }


def test_yfinance_sans_heure_ne_fabrique_pas_de_date():
    _, provenance = _resolve([], {"marketCap": 1_000})
    assert provenance["market_cap_source"] == "yfinance_info"
    assert provenance["market_cap_as_of"] is None
    assert provenance["market_cap_as_of_unavailable_reason"] == "source_gives_no_date"


def test_sans_capitalisation_aucune_source_n_est_nommee():
    cap, provenance = _resolve(RuntimeError(), RuntimeError())
    assert cap is None
    assert provenance == {
        "market_cap_source": None,
        "market_cap_as_of": None,
        "market_cap_as_of_unavailable_reason": "market_cap_unavailable",
    }


class _Cache:
    def __init__(self):
        self.ecrits = []

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        self.ecrits.append((key, value))


def test_la_provenance_est_cachee_avec_le_montant(monkeypatch):
    """Le signal est caché 6 h : la source doit y voyager avec son montant."""
    monkeypatch.setenv("EDGAR_IDENTITY", "FinTerminal test@example.com")
    cache = _Cache()
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=cache,
        limiter=RateLimiter(100_000),
    )

    async def _faux(*args, **kwargs):
        return {"transactions": [], "signal": {"market_cap_usd": 5.0}}

    monkeypatch.setattr(svc, "_run_metered", _faux)
    provenance = {"market_cap_source": "fmp_profile"}

    out = asyncio.run(
        svc.get_smart_money("EOG", market_cap=5.0, market_cap_provenance=provenance)
    )

    assert out["signal"] == {"market_cap_usd": 5.0, "market_cap_source": "fmp_profile"}
    assert cache.ecrits[0][1] == out
    assert int(EDGARService._SMART_MONEY_CACHE_VERSION.removeprefix("v")) >= 8

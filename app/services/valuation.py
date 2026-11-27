"""Coût du capital et DCF : récupération des entrées et cache.

La logique est pure et vit dans `app/services/dcf.py`. Ce module ne fait que
rassembler ses quatre entrées, toutes déjà servies ailleurs — c'est le même
partage que `quality` / `quality_scores`, et pour la même raison : un
correctif d'`xbrl_facts` ou de `risk_metrics` profite à la valorisation sans
qu'on y touche.

1. **`EDGARService.get_fundamentals_long`** — les séries XBRL (`len(CONCEPTS)`,
   qui se vérifie et ne se mémorise pas), dans la devise de présentation, avec
   les mêmes gates de couverture : regex US avant tout réseau, taxonomie après
   le fetch, et entité muette après le parse (404
   `entity_without_xbrl_facts`). Caché 7 jours.
2. **`RiskService.compute_ticker_risk_metrics`** — le bêta par RÉGRESSION de
   la PR #102, avec son R², son nombre d'observations, son seuil et son
   indice. Jamais un bêta recalculé ici : deux régressions du même titre qui
   divergeraient sans qu'aucun test ne casse est exactement ce que la doctrine
   du module unique interdit. Caché à la séance.
3. **yfinance** — le cours (`get_quote_snapshot`, TTL 60 s, JAMAIS `get_info`
   dont le TTL de 7 jours a déjà figé quatre lignes de portefeuille pendant
   une semaine) et le plan de splits, pour ramener le nombre d'actions XBRL
   dans la base d'aujourd'hui.
4. **FRED** — le taux sans risque des comptes en USD et les deux rendements
   Moody's du recoupement, déjà cachés 6 h par le client macro et partagés
   avec `/macro/us/*`. **Bundesbank** pour les comptes en EUR : le rendement
   quotidien des titres fédéraux à 9-10 ans, sans clé (R11-1b).

Aucune de ces quatre entrées ne fait tomber la réponse : une panne rend son
terme `null` avec sa raison, et le reste du payload vit. C'est la règle
transverse du dépôt, et elle a ici une conséquence utile — le coût de la dette
d'un émetteur sans charge d'intérêts publiée (RIO) est `null` pendant que son
coût des fonds propres est servi.

Le cache, et pourquoi sa clé est particulière
---------------------------------------------
**Le payload dépend du COURS.** Deux conséquences, et aucune n'est optionnelle :

- **la clé porte la date de séance** (`current_session`, dernière séance XNYS
  close), donc une réponse ne peut pas traverser une séance ;
- **le TTL est court** (`valuation`, 15 minutes). La date de séance seule ne
  suffirait pas : elle ne bouge pas de la journée, et une valorisation calculée
  à l'ouverture serait resservie à la clôture sur le cours de l'ouverture.

La clé porte aussi TOUS les paramètres qui changent la réponse — horizon,
croissance perpétuelle, prime surchargée, coût de la dette surchargé, les trois
hypothèses de scénario. Deux réponses différentes sous une même clé se
serviraient l'une pour l'autre ; c'est la leçon de `benchmark` dans la clé de
`risk-metrics`.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

import exchange_calendars as xcals
import pandas as pd

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import DataIncompleteError, TickerNotFoundError
from app.routing import get_data_sources
from app.services import analysts, dcf, equity_models, normalize
from app.services.quality_scores import MISSING_INPUTS
from app.services.risk import last_closed_session_date
from app.services.risk_metrics import MIN_SESSIONS_REGRESSION

logger = logging.getLogger(__name__)

PRICE_SOURCE = "yfinance"
BETA_SOURCE = "finterminal:ticker/risk-metrics"
RATES_SOURCE = "fred"


async def load_rates(
    currency: str | None, fred: Any, bundesbank: Any = None, *, today: date | None = None
) -> dict[str, Any]:
    """Les taux servis : sans risque de la devise des comptes + Moody's Baa/Aaa.

    Ne lève jamais. Une clé FRED absente ou une panne rend un dictionnaire
    vide, donc un taux `null` avec sa raison — jamais un taux inventé, et
    surtout jamais le taux d'une autre devise. Le taux EUR vient de la
    Bundesbank, sans clé : il ne dépend donc pas de FRED.
    """
    wanted: list[str] = []
    out: dict[str, Any] = {}
    spec = dcf.RISK_FREE_BY_CURRENCY.get((currency or "").upper())
    if spec is not None and spec["provider"] == "bundesbank":
        observed = await _load_bundesbank_latest(bundesbank, today or date.today())
        if observed is not None:
            out[spec["series_id"]] = observed
    elif spec is not None:
        wanted.append(spec["series_id"])
    wanted.extend(ref["series_id"] for ref in dcf.COST_OF_DEBT_REFERENCES.values())
    if fred is None or getattr(fred, "api_key", None) in (None, ""):
        logger.info("valuation : FRED non configuré, taux FRED servis à null")
        return out
    for series_id in wanted:
        try:
            observed = await fred.get_series_latest(series_id)
        except Exception as e:  # noqa: BLE001
            logger.info("valuation : série FRED %s indisponible (%s)", series_id, e)
            continue
        if observed and observed.get("value") is not None:
            out[series_id] = observed
    return out


async def _load_bundesbank_latest(bundesbank: Any, today: date) -> dict[str, Any] | None:
    """Dernière séance des titres fédéraux à 9-10 ans dans la fenêtre, ou `None`.

    Fenêtre de `RISK_FREE_EUR_WINDOW_DAYS` jours civils, bornée par dates
    (jamais par compte : piège 3 de `bundesbank.py`). Vide -> `None`, donc
    `rate_source_unavailable` : la moyenne mensuelle OCDE n'est PAS un repli,
    elle s'écarte de la séance du jour de 53 pb au p95 (Phase 0 §8.1).
    """
    if bundesbank is None:
        logger.info("valuation : Bundesbank non câblée, taux EUR servi à null")
        return None
    start = today - timedelta(days=dcf.RISK_FREE_EUR_WINDOW_DAYS)
    try:
        history = await bundesbank.get_bund_9_10y_yield_history(start, today)
    except Exception as e:  # noqa: BLE001
        logger.info("valuation : Bundesbank indisponible (%s)", e)
        return None
    if not history:
        return None
    day, value = history[-1]
    return {"date": day.isoformat(), "value": value}


async def load_market(symbol: str, yfsvc: Any) -> dict[str, Any]:
    """Cours courant, devise de cotation et plan de splits. Ne lève jamais.

    Le prix vient de `get_quote_snapshot` et de nulle part ailleurs : c'est le
    même `.info` que `get_info`, mais sous le TTL `quote` de 60 s. Le lire dans
    `get_info` le figerait sur la cadence du profil — sept jours, le défaut qui
    a servi AIXA à 41,27 contre 37,30 pendant une semaine.
    """
    if yfsvc is None:
        return {"status": "unavailable", "reason": "price_source_not_configured",
                "source": PRICE_SOURCE}
    try:
        quote = await yfsvc.get_quote_snapshot(symbol)
        splits = await yfsvc.get_splits(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("valuation : cours indisponible pour %s : %s", symbol, e)
        return {"status": "unavailable", "reason": "price_source_unavailable",
                "source": PRICE_SOURCE}
    quote = quote or {}
    price = quote.get("regularMarketPrice") or quote.get("currentPrice")
    if price is None:
        return {"status": "unavailable", "reason": "no_quoted_price",
                "source": PRICE_SOURCE}
    when = quote.get("regularMarketTime")
    if isinstance(when, (int, float)):
        price_date = datetime.fromtimestamp(float(when), tz=timezone.utc).date().isoformat()
    else:
        price_date = str(when)[:10] if when else None
    return {
        "status": "loaded",
        "reason": None,
        "source": PRICE_SOURCE,
        "price": float(price),
        "price_date": price_date,
        "quote_currency": quote.get("currency"),
        "exchange_timezone": quote.get("exchangeTimezoneName"),
        "market_state": quote.get("marketState"),
        "splits": _splits(splits),
    }


def _splits(raw: Any) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for when, ratio in (raw or {}).items():
        try:
            out.append((str(when)[:10], float(ratio)))
        except (TypeError, ValueError):
            continue
    return out


async def load_beta(symbol: str, risk: Any) -> dict[str, Any]:
    """Le bêta de `/ticker/{s}/risk-metrics`, jamais un bêta recalculé ici.

    Le bêta RETENU est le **bêta de Blume** (`0,67·β + 0,33`) et non le bêta
    brut : un coût du capital regarde devant, et les bêtas historiques
    reviennent vers 1. Les deux sont servis, avec l'erreur-type, le R², le
    nombre d'observations, son seuil et l'indice régressé — un bêta sans son R²
    ne dit pas si l'indice explique quoi que ce soit.

    Sous `MIN_SESSIONS_REGRESSION` (378 séances, seuil mesuré pour un
    écart-type du bêta ≤ 0,25), `risk_metrics` sert déjà `null` : on le
    recopie, on ne le contourne pas.
    """
    if risk is None:
        return dcf.term(None, reason="risk_service_not_configured", source=BETA_SOURCE)
    try:
        payload = await risk.compute_ticker_risk_metrics(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("valuation : bêta indisponible pour %s : %s", symbol, e)
        return dcf.term(None, reason="risk_metrics_unavailable", source=BETA_SOURCE)
    regression = (payload or {}).get("regression") or {}
    daily = regression.get("daily")
    benchmark = (payload or {}).get("benchmark") or {}
    common = {
        "source": BETA_SOURCE,
        "method": (
            "régression MCO des rendements quotidiens sur 5 ans, prix seuls des deux "
            "côtés (l'indice est un indice de prix), puis ajustement de Blume"
        ),
        "retained": "blume",
        "benchmark": {
            k: benchmark.get(k)
            for k in ("symbol", "name", "selection", "rule_key", "currency",
                      "currency_mismatch", "close_time_mismatch", "unavailable_reason")
            if k in benchmark
        },
        "observations_required": MIN_SESSIONS_REGRESSION,
    }
    if not daily:
        return dcf.term(
            None,
            reason=regression.get("unavailable_reason") or dcf.REASON_NO_BETA,
            observations=None, raw=None, blume=None, standard_error=None,
            r_squared=None, **common,
        )
    raw = (daily.get("beta") or {}).get("value")
    blume = (daily.get("beta_blume") or {}).get("value")
    return dcf.term(
        blume,
        reason=None if blume is not None
        else (daily.get("beta_blume") or {}).get("unavailable_reason"),
        observations=daily.get("observations"),
        raw=raw,
        blume=blume,
        standard_error=(daily.get("beta_standard_error") or {}).get("value"),
        r_squared=(daily.get("r_squared") or {}).get("value"),
        weekly=(regression.get("weekly") or {}).get("beta", {}).get("value")
        if regression.get("weekly") else None,
        **common,
    )


def build_cache_key(
    kind: str, symbol: str, session: date, params: dict[str, Any]
) -> str:
    """Clé de cache : famille, forme, titre, **date de séance**, paramètres.

    La date de séance ET les paramètres sont dans la clé. Sans la date, une
    réponse traverserait la nuit ; sans les paramètres, un `horizon_years=5`
    servirait la réponse d'un `horizon_years=10` demandé une minute plus tôt.
    """
    signature = ",".join(
        f"{k}={params[k]!r}" for k in sorted(params) if params[k] is not None
    ) or "default"
    return Cache.build_key(
        "valuation", kind, dcf.DCF_SHAPE_VERSION, symbol.upper(),
        session.isoformat(), signature,
    )


def current_session(now: datetime | None = None) -> date:
    """Dernière séance **XNYS close**, sans aucun appel.

    C'est la gate `_require_us_coverage` qui autorise le raccourci : les trois
    routes n'acceptent que des symboles `^[A-Z]{1,5}$`, donc des lignes cotées
    aux États-Unis, y compris les ADR de déposants étrangers (RIO). Demander
    son fuseau à la source pour retrouver New York coûterait un appel avant
    même de regarder le cache — et c'est le cache qui doit trancher en premier,
    sinon il ne fait plus économiser que le calcul pur, qui ne coûte rien.

    Le calendrier et non l'horloge (D50) : cette date est SERVIE
    (`as_of_session`) et affichée « séance de référence », et
    `last_closed_session_date` rendait Thanksgiving ou un samedi
    (`docs/phase0/seance-reference.md`). Hors des bornes du calendrier,
    l'horloge répond, et le journal le dit.
    """
    calendar = xcals.get_calendar("XNYS")
    instant = pd.Timestamp(now or datetime.now(tz=timezone.utc))
    day = pd.Timestamp(instant.tz_convert(calendar.tz).date())
    if not calendar.first_session < day <= calendar.last_session:
        logger.warning("valuation : %s hors du calendrier XNYS, séance lue à l'horloge",
                       day.date())
        return last_closed_session_date(now)
    if calendar.is_session(day) and instant >= calendar.session_close(day):
        return day.date()
    return calendar.date_to_session(day - pd.Timedelta(days=1), direction="previous").date()


async def _inputs(
    symbol: str, edgar: Any, yfsvc: Any, risk: Any, fred: Any, bundesbank: Any = None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Les quatre entrées. `get_fundamentals_long` est la seule à pouvoir lever.

    Elle porte la gate de couverture après fetch (taxonomie), et `_route` la
    laisse remonter jusqu'au handler `out_of_coverage` : l'attraper ici la
    transformerait en 500.
    """
    fundamentals = await edgar.get_fundamentals_long(symbol)
    market = await load_market(symbol.upper(), yfsvc)
    beta = await load_beta(symbol.upper(), risk)
    rates = await load_rates((fundamentals or {}).get("currency"), fred, bundesbank)
    return fundamentals, market, beta, rates


async def get_cost_of_capital(
    symbol: str,
    edgar: Any,
    yfsvc: Any,
    risk: Any,
    fred: Any,
    *,
    equity_risk_premium: float | None = None,
    cost_of_debt: float | None = None,
    bundesbank: Any = None,
) -> dict[str, Any]:
    """Payload `/cost-of-capital`, caché `valuation` (15 min, clé à la séance)."""
    cache: Cache = edgar.cache
    session = current_session()
    key = build_cache_key(
        "cost_of_capital", symbol, session,
        {"erp": equity_risk_premium, "kd": cost_of_debt},
    )
    cached = await cache.get(key)
    if cached is not None:
        return cached
    fundamentals, market, beta, rates = await _inputs(
        symbol, edgar, yfsvc, risk, fred, bundesbank
    )
    payload = dcf.build_cost_of_capital(
        symbol, fundamentals, market, rates, beta,
        equity_risk_premium=equity_risk_premium,
        cost_of_debt_override=cost_of_debt,
    )
    payload["computed_at"] = _now()
    payload["as_of_session"] = session.isoformat()
    await cache.set(key, payload, CACHE_TTL["valuation"])
    return payload


async def get_dcf(
    symbol: str,
    edgar: Any,
    yfsvc: Any,
    risk: Any,
    fred: Any,
    *,
    horizon_years: int = dcf.HORIZON_DEFAULT,
    terminal_growth: float | None = None,
    equity_risk_premium: float | None = None,
    cost_of_debt: float | None = None,
    revenue_growth: float | None = None,
    operating_margin: float | None = None,
    capex_pct_of_revenue: float | None = None,
    working_capital_pct_of_revenue: float | None = None,
    include_working_capital: bool = False,
    bundesbank: Any = None,
) -> dict[str, Any]:
    """Payload `/dcf` : DCF inversé d'abord, DCF direct FCFF ensuite.

    `include_working_capital` change la DÉFINITION du flux libre, donc il entre
    dans la clé de cache comme n'importe quel paramètre — sans quoi une réponse
    ΔBFR inclus serait resservie à un appelant qui ne l'a pas demandé, sous le
    même nom de champ et pendant les 15 minutes du TTL.
    """
    cache: Cache = edgar.cache
    session = current_session()
    key = build_cache_key("dcf", symbol, session, {
        "h": horizon_years, "g": terminal_growth, "erp": equity_risk_premium,
        "kd": cost_of_debt, "rg": revenue_growth, "om": operating_margin,
        "cx": capex_pct_of_revenue, "wc": working_capital_pct_of_revenue,
        "iwc": include_working_capital or None,
    })
    cached = await cache.get(key)
    if cached is not None:
        return cached
    fundamentals, market, beta, rates = await _inputs(
        symbol, edgar, yfsvc, risk, fred, bundesbank
    )
    cost_block = dcf.build_cost_of_capital(
        symbol, fundamentals, market, rates, beta,
        equity_risk_premium=equity_risk_premium,
        cost_of_debt_override=cost_of_debt,
    )
    cost_block["computed_at"] = _now()
    cost_block["as_of_session"] = session.isoformat()
    payload = dcf.build_dcf(
        cost_block,
        fundamentals,
        horizon_years=horizon_years,
        terminal_growth=terminal_growth,
        scenario_overrides={
            "revenue_growth": revenue_growth,
            "operating_margin": operating_margin,
            "capex_pct_of_revenue": capex_pct_of_revenue,
            "working_capital_pct_of_revenue": working_capital_pct_of_revenue,
        },
        include_working_capital=include_working_capital,
    )
    payload["computed_at"] = cost_block["computed_at"]
    payload["as_of_session"] = session.isoformat()
    await cache.set(key, payload, CACHE_TTL["valuation"])
    return payload


# ---------------------------------------------------------------------------
# DDM et residual income (R36-1) — `app/services/equity_models.py`
# ---------------------------------------------------------------------------


async def load_dividends(symbol: str, fmp: Any, yfsvc: Any) -> dict[str, Any]:
    """Versements, dans l'ordre du plan de `/dividends-splits`. Ne lève jamais.

    Une source qui répond vide (`DataIncompleteError` chez FMP, `{}` chez
    yfinance) A RÉPONDU : sans autre source, c'est `empty`, donc
    `no_dividend_rows`. Une source en PANNE n'en dit rien : si aucune n'a
    répondu, `unavailable` — jamais un « ne verse pas de dividende ».
    """

    fetchers = {
        "fmp": (lambda: fmp.get_dividends_history(symbol)) if fmp is not None else None,
        "yfinance": (lambda: yfsvc.get_dividends(symbol)) if yfsvc is not None else None,
    }
    answered: str | None = None
    for name in get_data_sources(symbol).get("dividends_splits", []):
        fetch = fetchers.get(name)
        if fetch is None:
            continue
        try:
            raw = await fetch()
        except (TickerNotFoundError, DataIncompleteError):
            answered = answered or name
            continue
        except Exception as e:  # noqa: BLE001
            logger.info("equity-valuation : dividendes %s indisponibles (%s) : %s",
                        name, symbol, e)
            continue
        rows = equity_models.parse_dividend_rows(name, raw)
        if rows:
            return {"status": "loaded", "source": name, "rows": rows}
        answered = answered or name
    if answered is not None:
        return {"status": "empty", "source": answered, "rows": []}
    return {"status": "unavailable", "source": None, "rows": []}


async def load_estimates(symbol: str, fmp: Any, yfsvc: Any) -> dict[str, Any]:
    """BPA prévus, dans l'ordre du plan de `/analyst-estimates`. Ne lève jamais.

    Même lecture que la route : FMP tel quel, yfinance traduit par
    `normalize.yfinance_estimates_to_fmp`, qui ajoute `reportedCurrency` —
    FMP n'en porte pas (KO, JPM, XOM sur la Phase 0 : `currency_unverified`).
    """

    async def _fmp() -> Any:
        return await fmp.get_analyst_estimates(symbol)

    async def _yf() -> Any:
        payload = await yfsvc.get_analyst_estimates(symbol)
        return normalize.yfinance_estimates_to_fmp(payload, symbol, analysts.today_utc())

    fetchers = {"fmp": _fmp if fmp is not None else None,
                "yfinance": _yf if yfsvc is not None else None}
    failed = False
    for name in get_data_sources(symbol).get("analyst_estimates", []):
        fetch = fetchers.get(name)
        if fetch is None:
            continue
        try:
            raw = await fetch()
        except (TickerNotFoundError, DataIncompleteError):
            continue
        except Exception as e:  # noqa: BLE001
            logger.info("equity-valuation : estimations %s indisponibles (%s) : %s",
                        name, symbol, e)
            failed = True
            continue
        rows = [
            {"date": row.get("date"), "eps_avg": row.get("epsAvg"),
             "currency": row.get("reportedCurrency"),
             "analysts": row.get("numAnalystsEps")}
            for row in (raw or []) if isinstance(row, dict)
        ]
        if rows:
            return {"status": "loaded", "source": name, "rows": rows}
    return {"status": "unavailable" if failed else "empty", "source": None, "rows": []}


async def load_served_yield(symbol: str, yfsvc: Any) -> float | None:
    """`dividendYield` de Yahoo, en POURCENTS, ou `None`. Ne lève jamais.

    Même `.info` que le cours de `load_market`, sous le TTL `quote` de 60 s :
    le second appel est servi par le cache.
    """
    if yfsvc is None:
        return None
    try:
        quote = await yfsvc.get_quote_snapshot(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("equity-valuation : rendement servi indisponible (%s) : %s", symbol, e)
        return None
    return dcf._f((quote or {}).get("dividendYield"))


async def get_equity_valuation(
    symbol: str,
    edgar: Any,
    yfsvc: Any,
    risk: Any,
    fred: Any,
    fmp: Any,
    *,
    d0_basis: str = equity_models.D0_TTM,
    stage_one_growth: float | None = None,
    stage_one_years: int = equity_models.STAGE_ONE_YEARS_DEFAULT,
    terminal_growth: float | None = None,
    equity_risk_premium: float | None = None,
    bundesbank: Any = None,
) -> dict[str, Any]:
    """Payload `/equity-valuation`, caché `valuation` (15 min, clé à la séance)."""
    cache: Cache = edgar.cache
    session = current_session()
    key = build_cache_key(f"equity_valuation_{equity_models.SHAPE_VERSION}", symbol, session, {
        "b": d0_basis, "g1": stage_one_growth, "n": stage_one_years,
        "g": terminal_growth, "erp": equity_risk_premium,
    })
    cached = await cache.get(key)
    if cached is not None:
        return cached
    fundamentals, market, beta, rates = await _inputs(
        symbol, edgar, yfsvc, risk, fred, bundesbank
    )
    upper = symbol.upper()
    dividends = await load_dividends(upper, fmp, yfsvc)
    estimates = await load_estimates(upper, fmp, yfsvc)
    served_yield = await load_served_yield(upper, yfsvc)
    payload = equity_models.build_equity_valuation(
        symbol, fundamentals, market, rates, beta, dividends, estimates, served_yield,
        today=date.today(),
        d0_basis=d0_basis,
        stage_one_growth=stage_one_growth,
        stage_one_years=stage_one_years,
        terminal_growth=terminal_growth,
        equity_risk_premium=equity_risk_premium,
    )
    payload["dividends"]["source_status"] = dividends["status"]
    payload["residual_income"]["estimates_status"] = estimates["status"]
    payload["computed_at"] = _now()
    payload["as_of_session"] = session.isoformat()
    await cache.set(key, payload, CACHE_TTL["valuation"])
    return payload


def _now() -> str:
    return (
        datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


__all__ = [
    "MISSING_INPUTS",
    "build_cache_key",
    "get_cost_of_capital",
    "get_dcf",
    "get_equity_valuation",
    "load_beta",
    "load_dividends",
    "load_estimates",
    "load_market",
    "load_rates",
]

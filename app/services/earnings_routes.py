"""Les sources des DEUX routes de dates de publication, en un seul endroit.

`GET /ticker/{s}/earnings-calendar` et `GET /ticker/{s}/earnings-surprises`
servent chacune une prochaine date de publication, par deux chaînes de sources
différentes. Le panneau calendrier de la watchlist (`watchlist_calendar`)
confronte les deux — et sa règle n'a de sens que s'il voit **exactement** ce
que la fiche titre voit.

D'où ce module : les deux routes et le panneau construisent leurs sources ICI.
Recopier les chaînes dans le panneau les ferait dériver au premier changement
d'ordre, et le panneau qualifierait « confirmée » une date que la fiche titre
ne sert plus.

Aucune des trois sources (Finnhub, FMP, yfinance) n'a de limiteur de débit dans
ce dépôt : chaque appel passe par la méthode de SON service, qui porte son
cache et sa traduction d'erreurs. Seuls SEC EDGAR et FINRA ont un limiteur, et
aucun des deux n'est concerné ici.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from app.config_routing import ROUTING_POLICY
from app.routing import ChainSource, EmptyAnswer, get_data_sources
from app.services import normalize
from app.utils.ticker_classifier import is_us_ticker as is_us_listed

logger = logging.getLogger(__name__)

# Les deux routes, nommées par leur chemin. Ce sont les noms sous lesquels le
# panneau sert chaque date : un nom de ROUTE et non de fournisseur, parce que la
# même route répond selon le titre par Finnhub, FMP ou yfinance, et que le
# fournisseur effectif est servi à côté, dans `source`.
CALENDAR_ROUTE = "earnings_calendar"
SURPRISES_ROUTE = "earnings_surprises"

# Fenêtre interrogée chez Finnhub, de part et d'autre d'aujourd'hui. Reprise
# telle quelle de la route d'origine.
CALENDAR_WINDOW_DAYS = 180

# Le seul motif pour lequel une source est SAUTÉE plutôt qu'essayée.
SKIP_NON_US_LISTING = "non_us_listing"


def calendar_route_sources(
    symbol: str, finnhub: Any, fmp: Any, today: date
) -> tuple[list[ChainSource], dict[str, str]]:
    """La chaîne de `/earnings-calendar` : Finnhub (US seulement), puis FMP.

    Rend la chaîne ET les sources sautées, avec leur motif. Les sautées ne sont
    pas des échecs : Finnhub gratuit ne couvre que les États-Unis, et le savoir
    avant d'appeler est ce qui permet au panneau de dire « une seule route
    répondra pour ce titre » au lieu de « une route a échoué ».
    """
    symbol = symbol.upper()
    to_date = today + timedelta(days=CALENDAR_WINDOW_DAYS)
    from_date = today - timedelta(days=CALENDAR_WINDOW_DAYS)

    async def _finnhub() -> Any:
        if finnhub is None:
            return None
        payload = await finnhub.get_earnings_calendar(
            from_date.isoformat(), to_date.isoformat(), symbol=symbol
        )
        if payload is None:
            return None
        rows = normalize.finnhub_earnings_to_fmp(payload)
        if rows:
            return rows
        # Seule une liste vide ÉCRITE est une réponse : un corps sans elle ne dit rien.
        return EmptyAnswer([]) if payload.get("earningsCalendar") == [] else None

    async def _fmp() -> Any:
        if fmp is None:
            return None
        return await fmp.get_earnings_surprises(symbol)

    builders: dict[str, Callable[[], Awaitable[Any]]] = {
        "finnhub": _finnhub,
        "fmp": _fmp,
    }
    skipped: dict[str, str] = {}
    if not is_us_listed(symbol):
        skipped["finnhub"] = SKIP_NON_US_LISTING
        logger.info(
            "routing %s/earnings-calendar : finnhub skipped (non-US ticker)", symbol
        )
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["earnings_calendar"]
        if name in builders and name not in skipped
    ]
    return sources, skipped


def surprises_route_fetchers(
    fmp: Any, yfsvc: Any
) -> dict[str, Callable[[str], Awaitable[Any]] | None]:
    """Les fournisseurs de `/earnings-surprises`, indexés comme `try_sources` les attend."""
    return {
        "fmp": (lambda s: fmp.get_earnings_surprises(s)) if fmp is not None else None,
        "edgar": None,
        "yfinance": (lambda s: yfsvc.get_earnings_dates(s)) if yfsvc is not None else None,
    }


def surprises_route_sources(symbol: str, fmp: Any, yfsvc: Any) -> list[ChainSource]:
    """La chaîne de `/earnings-surprises`, dans l'ordre du plan `_US`/`_INTL_ROUTING`.

    Le plan est celui que `try_sources` consomme pour la route d'origine
    (famille `earnings_calendar` de `app.routing`) : FMP puis yfinance aux
    États-Unis, yfinance seul ailleurs.
    """
    symbol = symbol.upper()
    fetchers = surprises_route_fetchers(fmp, yfsvc)
    plan = get_data_sources(symbol).get("earnings_calendar", [])

    def bind(fetch: Callable[[str], Awaitable[Any]]) -> Callable[[], Awaitable[Any]]:
        return lambda: fetch(symbol)

    return [(name, bind(fetchers[name])) for name in plan if fetchers.get(name)]

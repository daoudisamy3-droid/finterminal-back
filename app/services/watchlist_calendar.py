"""Le panneau calendrier de la watchlist — deux routes, et ce que leur accord établit.

Décisions : `docs/watchlist-calendar.md`. Mesures :
`docs/phase0/watchlist-secteurs-calendrier.md` partie B et son annexe
`docs/phase0/watchlist-calendrier-arbitrage-sources.md`.

## La règle, et pourquoi ce n'est pas une préférence de source

Deux routes déjà servies donnent une prochaine date de publication :
`/ticker/{s}/earnings-calendar` et `/ticker/{s}/earnings-surprises`. Mesuré sur
63 paires comparables : **29 accords, 34 désaccords**. Aucune source ne porte de
drapeau « date confirmée », et la vérification contre l'émetteur n'a pu être
faite que sur deux désaccords (`n = 2`) : elle établit une direction, pas une
fréquence.

Le panneau ne choisit donc jamais une date. Il QUALIFIE :

| les deux routes | statut | `dates` |
|---|---|---|
| même date, deux sources distinctes | `confirmed` | une date, les deux routes |
| dates différentes | `estimated` | **les deux dates**, chacune avec sa route |
| une seule a une date | `single_source` | une date, une route, et `single_source_cause` |
| aucune | `null` | `[]`, et `unavailable_reason` |

`confirmed` est une CONCORDANCE entre deux sources, pas une confirmation de
l'émetteur. Et aucune route n'est jamais présentée comme plus fiable que
l'autre : `dates` est trié par ordre chronologique, et les routes d'une même
date par ordre alphabétique.

## Deux vocabulaires, jamais mélangés

- `unavailable_reason` décrit une ABSENCE, avec le vocabulaire de
  `watchlist_metrics` : `not_published` (les routes ont répondu, aucune date à
  venir) ou `source_unavailable` (au moins une route muette).
- `status` décrit une date PRÉSENTE et ce que le recoupement en dit.

Un désaccord n'est pas une indisponibilité : le ranger dans
`unavailable_reason` ferait porter à un champ « pourquoi je n'ai rien » une
information « voici ce que j'ai, et à quel titre ».

## Aucune clé de cache posée ici

Les deux routes délèguent à des services qui cachent déjà : Finnhub 1 h
(`earnings_calendar`), FMP et yfinance 24 h (`earnings_dates`). Superposer une
clé de panneau créerait une troisième durée de vie, et c'est elle qui décidait
du moment où un passage `estimated` → `confirmed` devient visible.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any, Mapping, Sequence

from app.routing import try_sources_chain
from app.services.earnings_routes import (
    CALENDAR_ROUTE,
    SURPRISES_ROUTE,
    calendar_route_sources,
    surprises_route_sources,
)
from app.services.watchlist import SERIES_CONCURRENCY, WATCHLIST_MAX_SYMBOLS
from app.services.watchlist_metrics import REASON_NOT_PUBLISHED, REASON_SOURCE_SILENT

logger = logging.getLogger(__name__)

CALENDAR_SHAPE_VERSION = "v1"

# Les deux routes, dans l'ordre ALPHABÉTIQUE — qui n'est pas un ordre de
# préférence, et c'est pour ça qu'on ne prend pas celui de la découverte.
ROUTES = (CALENDAR_ROUTE, SURPRISES_ROUTE)
ROUTE_PATHS = {
    CALENDAR_ROUTE: "/api/v1/ticker/{symbol}/earnings-calendar",
    SURPRISES_ROUTE: "/api/v1/ticker/{symbol}/earnings-surprises",
}

# --- Statuts, ensemble FERMÉ -------------------------------------------------
STATUS_CONFIRMED = "confirmed"
STATUS_ESTIMATED = "estimated"
STATUS_SINGLE_SOURCE = "single_source"
STATUSES = (STATUS_CONFIRMED, STATUS_ESTIMATED, STATUS_SINGLE_SOURCE)

# --- Pourquoi une seule source, ensemble FERMÉ -------------------------------
#
# `single_source` dit qu'aucun recoupement n'a eu lieu. La cause dit si ça peut
# changer — c'est la seule chose qu'un lecteur a besoin de savoir pour décider
# de revenir voir.
CAUSE_LISTING_NOT_COVERED = "other_route_does_not_cover_listing"
CAUSE_OTHER_NOT_PUBLISHED = "other_route_not_published"
CAUSE_OTHER_UNAVAILABLE = "other_route_unavailable"
CAUSE_SAME_SOURCE = "same_underlying_source"
SINGLE_SOURCE_CAUSES = (
    CAUSE_LISTING_NOT_COVERED,
    CAUSE_OTHER_NOT_PUBLISHED,
    CAUSE_OTHER_UNAVAILABLE,
    CAUSE_SAME_SOURCE,
)

# Les deux vocabulaires de clé de date. Finnhub normalisé et FMP portent `date`,
# yfinance `Earnings Date`. Mesuré sur 63 paires : FMP répond pour 36,5 % des
# titres sur `/earnings-surprises`. Un filtre qui n'en connaîtrait qu'une
# perdrait un tiers des titres, pas une poignée.
DATE_KEYS = ("date", "Earnings Date")


def parse_publication_date(value: Any) -> date | None:
    """La date calendaire d'une valeur source, ou `null`. Ne devine rien.

    `2026-10-29` (Finnhub, FMP) comme `2026-10-29T16:00:00-04:00` (yfinance) :
    les dix premiers caractères sont la date DANS LE DÉCALAGE QUE LA SOURCE A
    ÉCRIT. On ne la reconvertit pas : un changement de fuseau ferait d'une
    publication à 20:00 à New York une publication le lendemain à Paris, et
    deux routes d'accord sortiraient en désaccord.
    """
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def next_publication(
    rows: Any, today: date
) -> tuple[date | None, str | None]:
    """La première date >= `today`, et la valeur source brute qui la porte.

    Aujourd'hui compte : une publication du jour est encore à venir pour qui
    ouvre le panneau le matin. Les lignes passées (résultats déjà publiés) sont
    ignorées, elles répondent à une autre question.
    """
    if not isinstance(rows, list):
        return None, None
    best: tuple[date, str] | None = None
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        raw = next((row[k] for k in DATE_KEYS if row.get(k)), None)
        parsed = parse_publication_date(raw)
        if parsed is None or parsed < today:
            continue
        if best is None or parsed < best[0]:
            best = (parsed, raw)
    return (best[0], best[1]) if best else (None, None)


def route_outcome(
    source: str, data: Any, today: date, skipped: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Ce qu'UNE route a rendu. Même forme pour les deux, toujours.

    - `source: "none"` : aucune source de la chaîne n'a répondu →
      `source_unavailable` ;
    - une source a répondu sans date à venir → `not_published`, ce qui inclut
      une réponse vide : la source a été jointe, elle n'a rien annoncé.

    `skipped_sources` nomme les sources SAUTÉES avant tout appel, avec leur
    motif. Une source sautée n'a pas échoué : elle ne couvre pas le titre.
    """
    next_date, raw = (None, None) if source == "none" else next_publication(data, today)
    if source == "none" or data is None:
        reason = REASON_SOURCE_SILENT
    elif next_date is None:
        reason = REASON_NOT_PUBLISHED
    else:
        reason = None
    return {
        "source": source if data is not None else "none",
        "next_date": next_date.isoformat() if next_date else None,
        "source_value": raw,
        "unavailable_reason": reason,
        "skipped_sources": dict(skipped or {}),
    }


def _structurally_absent(outcome: Mapping[str, Any]) -> bool:
    """Une route qui n'a rien rendu PARCE QU'une source ne couvre pas le titre.

    Aujourd'hui : `/earnings-calendar` sur un titre hors États-Unis. Finnhub est
    sauté, FMP prend le relais et ne répond pas hors US (mesuré 0/5). Ce n'est
    pas une panne, c'est la carte de couverture — et une panne se retente, pas
    une carte de couverture.
    """
    return outcome["source"] == "none" and bool(outcome["skipped_sources"])


def _single_source_cause(
    dated: Sequence[tuple[str, Mapping[str, Any]]],
    undated: Sequence[tuple[str, Mapping[str, Any]]],
) -> str:
    if len(dated) == 2:
        return CAUSE_SAME_SOURCE
    other = undated[0][1]
    if _structurally_absent(other):
        return CAUSE_LISTING_NOT_COVERED
    if other["unavailable_reason"] == REASON_NOT_PUBLISHED:
        return CAUSE_OTHER_NOT_PUBLISHED
    return CAUSE_OTHER_UNAVAILABLE


def build_item(
    symbol: str,
    calendar: Mapping[str, Any],
    surprises: Mapping[str, Any],
) -> dict[str, Any]:
    """Une ligne servie. Les clés sont TOUJOURS les mêmes, date ou pas."""
    routes = {CALENDAR_ROUTE: dict(calendar), SURPRISES_ROUTE: dict(surprises)}
    dated = [(name, routes[name]) for name in ROUTES if routes[name]["next_date"]]
    undated = [(name, routes[name]) for name in ROUTES if not routes[name]["next_date"]]

    by_date: dict[str, list[str]] = {}
    for name, outcome in dated:
        by_date.setdefault(outcome["next_date"], []).append(name)
    dates = [
        {"date": value, "routes": sorted(names)}
        for value, names in sorted(by_date.items())
    ]

    status: str | None
    cause: str | None = None
    spread: int | None = None
    reason: str | None = None

    if not dated:
        status = None
        # Une route structurellement absente ne vote pas : sans elle, un titre
        # hors US dont yfinance n'a rien annoncé sortirait en
        # `source_unavailable` et appellerait une relance qui ne rendra jamais
        # rien.
        voters = [o for _, o in undated if not _structurally_absent(o)] or [
            o for _, o in undated
        ]
        silent = any(o["unavailable_reason"] == REASON_SOURCE_SILENT for o in voters)
        reason = REASON_SOURCE_SILENT if silent else REASON_NOT_PUBLISHED
    elif len(dated) == 2 and dated[0][1]["source"] == dated[1][1]["source"]:
        # Les deux routes tombent sur le MÊME fournisseur — `/earnings-calendar`
        # replié sur FMP, et `/earnings-surprises` servi par FMP. C'est un seul
        # appel, sous une seule clé de cache, lu deux fois : rien n'a été
        # recoupé, et `confirmed` serait un faux vert.
        status = STATUS_SINGLE_SOURCE
        cause = _single_source_cause(dated, undated)
    elif len(dated) == 2:
        if len(dates) == 1:
            status = STATUS_CONFIRMED
        else:
            status = STATUS_ESTIMATED
            first = date.fromisoformat(dates[0]["date"])
            last = date.fromisoformat(dates[-1]["date"])
            spread = (last - first).days
    else:
        status = STATUS_SINGLE_SOURCE
        cause = _single_source_cause(dated, undated)

    return {
        "symbol": symbol,
        "status": status,
        "dates": dates,
        "spread_days": spread,
        "single_source_cause": cause,
        "unavailable_reason": reason,
        "routes": routes,
    }


def empty_item(symbol: str, today: date) -> dict[str, Any]:
    """La ligne d'un titre pour lequel rien n'a pu être chargé. Même forme."""
    silent = route_outcome("none", None, today)
    return build_item(symbol, silent, dict(silent))


async def load_calendar(
    finnhub: Any,
    fmp: Any,
    yfinance: Any,
    symbols: Sequence[str],
    today: date,
) -> dict[str, dict[str, Any]]:
    """`{symbole: ligne}`. Ne lève JAMAIS.

    Pour chaque titre, les deux chaînes partent en parallèle. Chaque CHAÎNE
    occupe une place sous `SERIES_CONCURRENCY` — la même constante que les
    colonnes gratuites et payantes, pour que les trois chemins ne dérivent pas.
    C'est une borne de concurrence, pas un limiteur de débit : ni Finnhub, ni
    FMP, ni yfinance n'en ont dans ce dépôt.

    Les chaînes sont celles des routes d'origine (`earnings_routes`), exécutées
    par `try_sources_chain` : une source qui lève passe à la suivante, et une
    chaîne entièrement muette rend `("none", None)`, jamais une exception.
    """
    ordered = list(dict.fromkeys(symbols))
    if not ordered:
        return {}
    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)

    async def chain(symbol: str, sources: list) -> tuple[str, Any]:
        async with semaphore:
            try:
                return await try_sources_chain(sources, symbol)
            except Exception as e:  # noqa: BLE001
                logger.warning("watchlist calendar : chaîne %s inaccessible (%s)", symbol, e)
                return "none", None

    async def one(symbol: str) -> tuple[str, dict[str, Any]]:
        calendar_sources, skipped = calendar_route_sources(symbol, finnhub, fmp, today)
        surprises_sources = surprises_route_sources(symbol, fmp, yfinance)
        (cal_source, cal_data), (sur_source, sur_data) = await asyncio.gather(
            chain(symbol, calendar_sources), chain(symbol, surprises_sources)
        )
        return symbol, build_item(
            symbol,
            route_outcome(cal_source, cal_data, today, skipped),
            route_outcome(sur_source, sur_data, today),
        )

    return dict(await asyncio.gather(*(one(s) for s in ordered)))


def build_payload(
    items: Sequence[Mapping[str, Any]], *, as_of: date, total: int | None = None
) -> dict[str, Any]:
    """L'enveloppe de `GET /watchlist/calendar`. 200 avec `items: []` sur liste vide."""
    return {
        "shape_version": CALENDAR_SHAPE_VERSION,
        "as_of": as_of.isoformat(),
        "max_symbols": WATCHLIST_MAX_SYMBOLS,
        "count": len(items),
        "total": len(items) if total is None else total,
        "routes": dict(ROUTE_PATHS),
        "statuses": list(STATUSES),
        "items": list(items),
        "note": (
            "Chaque titre est interrogé par deux routes. `confirmed` : même "
            "date par deux sources distinctes — une concordance, pas une "
            "confirmation de l'émetteur. `estimated` : dates différentes, les "
            "deux sont servies dans `dates` et aucune n'est la bonne. "
            "`single_source` : une seule route a une date, rien n'est recoupé, "
            "et `single_source_cause` dit si ça peut changer. Aucune route "
            "n'est présentée comme plus fiable que l'autre : `dates` est trié "
            "par date, les routes par ordre alphabétique. Sans date, `status` "
            "est `null` et `unavailable_reason` vaut `not_published` ou "
            "`source_unavailable`. Une date yfinance est lue dans le décalage "
            "horaire que la source a écrit, jamais reconvertie."
        ),
    }

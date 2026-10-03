"""Le calendrier des dividendes À VENIR, ligne par ligne de portefeuille.

Décision : `docs/yahoo-calendar-dates.md`. Mesures :
`docs/phase0/yahoo-calendar-dates.md`.

## « À venir » exige un filtre, et c'est la mesure qui le dit

Deux tiers des `Ex-Dividend Date` mesurées le 2026-10-04 sont **dans le passé**,
et le pire cas est `1989-08-08` (KEX). Le nom du champ ne dit rien de sa
fraîcheur : la source sert la dernière date qu'elle connaît, pas la prochaine.

Un écran « dividendes à venir » qui recopierait ce champ annoncerait donc un
dividende versé il y a trente-sept ans comme à venir. **C'est le défaut que ce
module existe pour ne pas livrer.** La règle : on sert la date telle qu'elle est,
avec son caractère passé ou à venir CALCULÉ, et `upcoming_count` ne compte que
les lignes réellement à venir. Jamais une promesse.

## Ce module ne remplace PAS `dividend_reconciliation`, et la ligne de partage est nette

| | `dividend_reconciliation` | ici |
|---|---|---|
| question | qu'ai-je TOUCHÉ, et qu'est-ce qui manque ? | qu'est-ce qui ARRIVE ? |
| source des dates | `Ticker.dividends` (détachements PASSÉS, avec montant) | `Ticker.calendar` (prochaine date annoncée) |
| date de paiement | **inférée** de la transaction `DIVIDEND` rapprochée | **lue** chez la source, ou `null` |
| sert | `/portfolio/summary` | `/portfolio/dividends/calendar` |

Les deux sont complémentaires et aucun ne doit lire la source de l'autre : le
rapprochement a besoin d'un montant (que `calendar` ne donne pas), le calendrier
a besoin d'une date future (que `dividends` ne donne pas).

## Trois états, jamais confondus

- `upcoming` / `past` — une date EXISTE, et son rapport à aujourd'hui est dit.
- `status: null` + `not_served_by_source` — la source a répondu, sans date de
  dividende. C'est un FAIT sur l'émetteur (TMDX, TTAN mesurés).
- `status: null` + `source_unavailable` — la source est muette (4 titres mesurés
  LÈVENT). Ce n'est pas un fait sur l'émetteur, et rappeler plus tard peut servir.

Même distinction que `none_detached` contre `unknown` dans
`dividend_reconciliation`, et pour la même raison : affirmer « ne verse pas de
dividende » parce qu'une source a échoué serait une donnée inventée.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any, Mapping, Sequence

from app.services.calendar_dates import REASON_NOT_SERVED, build_dates
from app.services.watchlist import SERIES_CONCURRENCY
from app.services.watchlist_metrics import REASON_SOURCE_SILENT

logger = logging.getLogger(__name__)

SHAPE_VERSION = "v1"

STATUS_UPCOMING = "upcoming"
STATUS_PAST = "past"
STATUSES = (STATUS_UPCOMING, STATUS_PAST)

# Réexportés pour que l'appelant et les tests lisent un seul vocabulaire.
__all__ = [
    "SHAPE_VERSION",
    "STATUSES",
    "STATUS_PAST",
    "STATUS_UPCOMING",
    "REASON_NOT_SERVED",
    "REASON_SOURCE_SILENT",
    "build_item",
    "build_payload",
    "load_calendar",
]


def build_item(
    ticker: str,
    quote_symbol: str,
    raw: Mapping[str, Any] | None,
    *,
    today: date,
    silent: bool = False,
) -> dict[str, Any]:
    """Une ligne servie. Les clés sont TOUJOURS les mêmes, date ou pas.

    `silent=True` dit que la source a été appelée et n'a pas répondu — à ne pas
    confondre avec un `raw` vide, qui est une réponse.

    `quote_symbol` est servi parce qu'il peut différer du ticker de portefeuille
    (`AIXA` est coté `AIXA.DE`) et parce que deux lignes peuvent le partager :
    sans lui, deux lignes portant la même date se liraient comme deux dividendes
    distincts.

    La date de résultats de `calendar` n'est volontairement PAS reprise ici :
    elle vit sur la fiche, accompagnée de son avertissement d'indépendance
    (`calendar_dates.EARNINGS_DATE_INDEPENDENCE`). La répéter sans
    l'avertissement la ferait passer pour une donnée recoupée.
    """
    dates = build_dates(raw, today=today)
    ex_dividend = dates["ex_dividend"]

    if ex_dividend["is_upcoming"] is True:
        status: str | None = STATUS_UPCOMING
    elif ex_dividend["is_upcoming"] is False:
        status = STATUS_PAST
    else:
        status = None

    if status is not None:
        reason: str | None = None
    elif silent:
        reason = REASON_SOURCE_SILENT
    else:
        reason = REASON_NOT_SERVED

    return {
        "ticker": ticker.upper(),
        "quote_symbol": quote_symbol.upper(),
        "status": status,
        "ex_dividend": ex_dividend,
        "dividend_payment": dates["dividend_payment"],
        "pair_consistent": dates["pair_consistent"],
        "unavailable_reason": reason,
    }


async def load_calendar(
    yfinance: Any,
    lines: Sequence[tuple[str, str]],
    today: date,
) -> dict[str, dict[str, Any]]:
    """`{ticker de portefeuille: ligne}`. Ne lève JAMAIS.

    `lines` est une suite de `(ticker de portefeuille, symbole de cotation)`.

    **Un appel par symbole de COTATION, pas par ligne.** `AIXA` et `AIXA.DE`
    sont deux lignes ouvertes du même émetteur et partagent leur cotation : sans
    déduplication, le portefeuille réel coûterait 6 appels pour 5 symboles, et
    les deux lignes pourraient servir deux réponses différentes du même symbole
    si le cache expirait entre les deux.

    `SERIES_CONCURRENCY` borne la concurrence — la même constante que les trois
    chemins watchlist, pour qu'ils ne dérivent pas. C'est une borne de
    concurrence et pas un limiteur de débit : yfinance n'en a pas dans ce dépôt
    (seuls SEC EDGAR, FINRA, CFTC et FRED en ont, un par régulateur).
    """
    ordered = list(dict.fromkeys(lines))
    if not ordered:
        return {}

    symbols = list(dict.fromkeys(quote for _, quote in ordered))
    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)

    async def one(symbol: str) -> tuple[str, Mapping[str, Any] | None, bool]:
        async with semaphore:
            try:
                return symbol, await yfinance.get_calendar(symbol), False
            except Exception as e:  # noqa: BLE001
                # Tout échec est une source MUETTE, y compris un 404 : le 404 de
                # Yahoo sur un symbole qu'il ne connaît pas n'affirme rien sur
                # les dividendes de l'émetteur. Pas d'`except` silencieux — le
                # motif est journalisé et l'absence est servie, nommée.
                logger.warning(
                    "calendrier dividendes : %s muet (%s: %s)",
                    symbol,
                    type(e).__name__,
                    e,
                )
                return symbol, None, True

    fetched = {
        symbol: (raw, silent)
        for symbol, raw, silent in await asyncio.gather(*(one(s) for s in symbols))
    }

    out: dict[str, dict[str, Any]] = {}
    for ticker, quote in ordered:
        raw, silent = fetched.get(quote, (None, True))
        out[ticker.upper()] = build_item(
            ticker, quote, raw, today=today, silent=silent
        )
    return out


def build_payload(
    items: Sequence[Mapping[str, Any]], *, as_of: date
) -> dict[str, Any]:
    """L'enveloppe de `GET /portfolio/dividends/calendar`. 200 avec `items: []` sur portefeuille vide.

    Tri : les lignes À VENIR d'abord, par date de détachement croissante — c'est
    la question posée. Viennent ensuite les lignes passées (de la plus récente à
    la plus ancienne, le dernier détachement étant le plus informatif), puis
    celles sans date. À ticker égal, l'ordre alphabétique tranche, pour que deux
    appels rendent le même ordre.

    `count` et `upcoming_count` sont servis côte à côte : c'est la SEULE façon de
    voir qu'un portefeuille de six lignes n'a qu'un dividende à venir, au lieu
    de lire six lignes et de supposer six dividendes.
    """
    ordered = sorted(
        items,
        key=lambda i: (
            0 if i["status"] == STATUS_UPCOMING else 1 if i["status"] == STATUS_PAST else 2,
            (i["ex_dividend"]["date"] or "")
            if i["status"] == STATUS_UPCOMING
            else (
                # Passées : décroissant. On inverse par le complément du jour
                # julien plutôt que par une chaîne négative, qui ne se trie pas.
                -(i["ex_dividend"]["days_until"] or 0)
                if i["status"] == STATUS_PAST
                else 0
            ),
            i["ticker"],
        ),
    )
    return {
        "shape_version": SHAPE_VERSION,
        "as_of": as_of.isoformat(),
        "count": len(ordered),
        "upcoming_count": sum(1 for i in ordered if i["status"] == STATUS_UPCOMING),
        "statuses": list(STATUSES),
        "items": list(ordered),
        "note": (
            "`upcoming_count` est le nombre de lignes dont le détachement est "
            "À VENIR, et il est presque toujours inférieur à `count` : deux "
            "tiers des dates servies par la source sont dans le PASSÉ (jusqu'à "
            "1989 sur un titre mesuré), parce que le champ porte la dernière "
            "date connue et non la prochaine. Chaque ligne dit son `status` "
            "(`upcoming`/`past`) et son `days_until` signé. `status: null` "
            "distingue deux absences : `not_served_by_source` (la source a "
            "répondu, ce titre n'a pas de calendrier de dividende — un FAIT) et "
            "`source_unavailable` (la source est muette — rappeler peut "
            "servir). La date de paiement est ABSENTE sur la majorité des "
            "titres et reste alors `null` : elle n'est JAMAIS dérivée du "
            "détachement, les décalages réels mesurés allant de +5 à +41 jours. "
            "Deux lignes peuvent partager un `quote_symbol` (AIXA et AIXA.DE) : "
            "c'est une cotation commune, pas deux dividendes. Ce calendrier ne "
            "dit RIEN des dividendes déjà touchés — ils se lisent dans "
            "`dividends_reconciliation` de /portfolio/summary."
        ),
    }

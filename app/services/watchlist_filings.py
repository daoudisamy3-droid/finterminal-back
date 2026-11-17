"""Les nouveaux dépôts SEC des titres suivis — ce qui est arrivé, et à quelle heure.

Décisions : `docs/phase0/depots-watchlist.md` §5 (lot R22-0).

## La source : l'index `submissions`, relu sous 15 minutes

La SEC publie l'index `submissions/CIK….json` à jour « en temps réel », délai
typique « inférieur à une seconde » (page des API EDGAR, lue le 2026-11-16).
Il porte l'heure d'acceptation de chaque dépôt, mesurée sur **62 lignes sur
62** de la watchlist. Le retard d'un « nouveau dépôt » venait donc de NOTRE
cache : `/filings` garde l'index 24 h. Ce panneau le relit sous une clé à lui,
`filings_fresh`, de 15 minutes — au pire 0,7 Mo et une requête par titre par
quart d'heure d'ouverture, loin des 10 requêtes par seconde que `SEC_LIMITER`
tient déjà. Le cache de 24 h de `/filings` ne bouge pas.

## « Nouveau depuis » se lit sur l'heure d'acceptation, jamais sur la date

Neuf lignes sur 62 sont acceptées le soir à New York, donc un jour UTC plus
tard que leur `filingDate` : la fenêtre et le tri portent sur `accepted_at`.
Une ligne sans heure lisible n'est pas jetée ; elle garde `accepted_at: null`
avec sa raison, entre dans la fenêtre par sa date de dépôt, et se range après
les lignes horodatées.

## La famille, une liste fermée — pas une appréciation

46 lignes sur 62 (74,2 %) sont des formes d'initiés : elles noient le reste.
Chaque ligne porte donc `family` (`insider` ou `other`), tirée de la liste
fermée `INSIDER_FORMS`, pour que l'écran puisse les replier. `core_type` n'est
pas lu : il vaut `XBRL` sur les 8-K et 10-Q, ce qui dit le format, pas la
famille. Aucun « dépôt important », aucune couleur : les événements qualifiés
restent dans `/filing-alerts`.

## Le CIK lu est celui de la table SEC

`company_tickers.json`, celui qui dépose AUJOURD'HUI. La fusion avec un CIK
déclarant (`get_submissions_resolved`, cas `XOM`) ne change rien aux dépôts
récents — elle ajoute de l'histoire — et elle coûte jusqu'à trois appels de
plus sur un cache froid : elle n'est pas faite ici.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Sequence

from app.config import CACHE_TTL
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik
from app.services.filing_alerts import filing_url, parse_items

logger = logging.getLogger(__name__)

SHAPE_VERSION = "v1"

# Durée de la clé `filings_fresh`, tranchée en Phase 0 (C5, D5) : LUE dans la
# config, jamais recopiée, pour que le payload dise la durée réellement posée.
FRESH_INDEX_TTL_SECONDS = CACHE_TTL["filings_fresh"]

# Fenêtre : 30 jours par défaut (21 dépôts sur la watchlist au 2026-11-16).
# 90 au plus : c'est la profondeur mesurée, et `filings.recent` porte au moins
# l'année écoulée.
DAYS_DEFAULT = 30
DAYS_MIN = 1
DAYS_MAX = 90

# Borne servie avec son compte caché. Une ligne pèse 247 à 264 o en JSON
# compact (Phase 0 D4) : 500 lignes tiennent sous 135 Ko, loin du plafond MCP
# de 200 Ko. Au défaut, 200 lignes ≈ 10 fois la watchlist à 30 jours.
LIMIT_DEFAULT = 200
LIMIT_MAX = 500

# Formes d'initiés : déclarations de détention et de transactions (3, 4, 5) et
# avis de vente envisagée (144), avec leurs amendements. Liste FERMÉE : une
# forme inconnue tombe dans `other`, jamais dans `insider` par ressemblance.
INSIDER_FORMS = frozenset(
    {"3", "3/A", "4", "4/A", "5", "5/A", "144", "144/A"}
)

SOURCE = "sec_edgar_submissions"


def family_of(form: Any) -> str:
    """`insider` si la forme est dans `INSIDER_FORMS`, `other` sinon."""
    return "insider" if str(form or "").strip().upper() in INSIDER_FORMS else "other"


def parse_acceptance(raw: Any) -> datetime | None:
    """`"2026-11-03T21:05:48.000Z"` → instant UTC, ou `None`.

    La colonne est en UTC : un 10-Q d'ARDX accepté à 21:05 Z porte la date du
    jour ; lu en heure de New York il passerait au lendemain (Phase 0 D1). Une
    chaîne sans fuseau n'est pas devinée : `None`.
    """
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).replace(microsecond=0)


def iso_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_day(raw: Any) -> date | None:
    try:
        return date.fromisoformat(str(raw or "").strip())
    except ValueError:
        return None


def rows_from_index(
    symbol: str, submissions: Any, since: datetime
) -> list[dict[str, Any]]:
    """Les dépôts de `filings.recent` acceptés depuis `since`, une ligne chacun.

    Colonnes parallèles : tronquées à la plus courte des trois obligatoires,
    pour ne jamais associer l'heure d'un dépôt au numéro d'un autre (même règle
    que `filing_alerts._columns`).
    """
    if not isinstance(submissions, dict):
        return []
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return []
    forms = list(recent.get("form") or [])
    days = list(recent.get("filingDate") or [])
    accessions = list(recent.get("accessionNumber") or [])
    size = min(len(forms), len(days), len(accessions))
    accepted = list(recent.get("acceptanceDateTime") or [])
    items_column = list(recent.get("items") or [])
    cik = submissions.get("cik")
    since_day = since.date()

    out: list[dict[str, Any]] = []
    for i in range(size):
        form = str(forms[i] or "").strip()
        filing_day = _parse_day(days[i])
        moment = parse_acceptance(accepted[i] if i < len(accepted) else None)
        if moment is not None:
            if moment < since:
                continue
        elif filing_day is None or filing_day < since_day:
            continue
        items = parse_items(items_column[i] if i < len(items_column) else None)
        accession = str(accessions[i] or "").strip()
        row: dict[str, Any] = {
            "symbol": symbol,
            "form": form or None,
            "family": family_of(form),
            "items": items or None,
            "filing_date": filing_day.isoformat() if filing_day else None,
            "accepted_at": iso_utc(moment) if moment else None,
            "accession": accession or None,
            "url": filing_url(cik, accession),
        }
        if moment is None:
            row["accepted_at_unavailable_reason"] = "not_published"
        out.append(row)
    return out


def sort_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Plus récemment accepté d'abord ; les lignes sans heure après, par date
    de dépôt décroissante ; départage stable par symbole puis numéro."""
    # Deux passes stables : départage croissant, puis l'ordre principal.
    rows = sorted(rows, key=lambda r: (r["symbol"], r["accession"] or ""))
    return sorted(
        rows,
        key=lambda r: (
            r["accepted_at"] is not None,
            r["accepted_at"] or "",
            r["filing_date"] or "",
        ),
        reverse=True,
    )


def symbol_entry(
    symbol: str,
    status: str,
    *,
    cik: Any = None,
    entity_name: Any = None,
    in_window: int | None = None,
    latest_accepted_at: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """L'état de lecture d'un titre : jamais retiré en silence.

    `status` : `read`, `out_of_coverage` (hors SEC, structurel),
    `not_in_sec_tickers` (absent de la table SEC), `source_unavailable` (la
    seule qui vaille une nouvelle tentative).
    """
    return {
        "symbol": symbol,
        "status": status,
        "cik": str(cik).zfill(10) if cik not in (None, "") else None,
        "entity_name": entity_name or None,
        "in_window": in_window,
        "latest_accepted_at": latest_accepted_at,
        "reason": reason,
    }


def latest_acceptance(submissions: Any) -> str | None:
    """L'heure du dépôt le plus récent de l'index, fenêtre ou pas."""
    recent = ((submissions or {}).get("filings") or {}).get("recent") or {}
    moments = [
        m for m in (parse_acceptance(v) for v in recent.get("acceptanceDateTime") or []) if m
    ]
    return iso_utc(max(moments)) if moments else None


async def _read_one(edgar: Any, symbol: str) -> tuple[str, Any, str | None]:
    """`(status, index, raison)` pour un titre ; ne lève jamais."""
    if not may_have_sec_cik(symbol):
        return (
            "out_of_coverage",
            None,
            "couverture SEC limitée aux émetteurs US : aucun index de dépôts",
        )
    if edgar is None:
        return "source_unavailable", None, "service SEC non configuré"
    try:
        return "read", await edgar.get_submissions_fresh(symbol), None
    except TickerNotFoundError:
        return (
            "not_in_sec_tickers",
            None,
            "symbole absent de la table company_tickers de la SEC",
        )
    except (SourceUnavailableError, RateLimitError, DataIncompleteError) as e:
        logger.warning("watchlist filings %s : index muet (%s)", symbol, e)
        return "source_unavailable", None, f"index SEC muet : {type(e).__name__}"


async def load_filings(
    edgar: Any,
    symbols: Sequence[str],
    *,
    now: datetime,
    days: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """`(lignes non triées, état par titre)` — un index par titre, en parallèle."""
    since = now - timedelta(days=days)
    results = await asyncio.gather(*(_read_one(edgar, s) for s in symbols))
    rows: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    for symbol, (status, index, reason) in zip(symbols, results):
        if status != "read":
            entries.append(symbol_entry(symbol, status, reason=reason))
            continue
        mine = rows_from_index(symbol, index, since)
        rows.extend(mine)
        entries.append(
            symbol_entry(
                symbol,
                "read",
                cik=index.get("cik") if isinstance(index, dict) else None,
                entity_name=index.get("name") if isinstance(index, dict) else None,
                in_window=len(mine),
                latest_accepted_at=latest_acceptance(index),
            )
        )
    return rows, entries


def build_payload(
    rows: list[dict[str, Any]],
    entries: list[dict[str, Any]],
    *,
    now: datetime,
    days: int,
    limit: int,
    total_symbols: int,
) -> dict[str, Any]:
    """L'enveloppe servie. 200 avec `items: []` sur watchlist vide."""
    ordered = sort_rows(rows)
    kept = ordered[:limit]
    return {
        "shape_version": SHAPE_VERSION,
        "source": SOURCE,
        "as_of": iso_utc(now),
        "window": {
            "days": days,
            "since": iso_utc(now - timedelta(days=days)),
            "basis": "accepted_at",
        },
        "freshness": {
            "index_cache_seconds": FRESH_INDEX_TTL_SECONDS,
            "note": (
                "La SEC publie l'index à jour en temps réel (délai typique "
                "inférieur à une seconde) ; le retard servi est celui du cache, "
                "15 minutes au plus."
            ),
        },
        "families": {"insider": sorted(INSIDER_FORMS, key=lambda f: (len(f), f))},
        "limit": limit,
        "total": len(ordered),
        "count": len(kept),
        "truncated": len(ordered) > len(kept),
        "items": kept,
        "symbols": entries,
        "total_symbols": total_symbols,
    }

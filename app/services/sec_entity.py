"""Bloc `sec_entity` de `/profile` : l'identité que la SEC déclare (R7-1).

Relais LÉGER de champs que le back lit déjà dans l'index `submissions` — pour
`/filings` (index entier, 54 à 184 Ko, refusé par le MCP au-delà de 200 Ko) et
pour `/quality` (le seul `sic`). Ici, 285 à 339 octets par titre au format
compact (mesuré, `docs/phase0/profil-sec.md` §4, C4).

**Le CIK lu est celui de la table** (`company_tickers.json`, via
`EDGARService.get_submissions`), jamais le CIK déclarant d'une fusion : mesuré
sur XOM et DMRC, le déclarant sert `exchanges: []` et `tickers: []`, et les
trois autres champs de la feuille sont identiques des deux côtés (§4, C2). Le
bloc le dit dans `cik_basis`.

Rien n'est corrigé : la coquille de la SEC chez RS (« & of fices ») et le code
pays EDGAR de RIO (`X0`) sortent tels que servis.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik

logger = logging.getLogger(__name__)

SOURCE = "sec_submissions"
CIK_BASIS = "company_tickers_table"

# Raisons d'un bloc `null`, une par cause, jamais fusionnées.
REASON_OUT_OF_COVERAGE = "out_of_coverage"
REASON_NOT_IN_TABLE = "not_in_sec_ticker_table"
REASON_SOURCE_UNAVAILABLE = "source_unavailable"
REASON_EMPTY = "empty_submissions"

# Raison d'une liste de places `null` alors que le bloc est servi.
LISTINGS_LENGTH_MISMATCH = "tickers_exchanges_length_mismatch"

# Séparateur HTML que la SEC place dans `category` quand un déposant cumule
# deux statuts — mesuré chez DMRC, 1 titre sur 11 :
# « Non-accelerated filer<br>Smaller reporting company ».
_CATEGORY_SEPARATOR = re.compile(r"<br\s*/?>", re.IGNORECASE)

_MMDD = re.compile(r"^(\d{2})(\d{2})$")
_DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _text(value: Any) -> str | None:
    """Chaîne servie, ou `None` pour une absence. Jamais une valeur inventée."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def filer_category(raw: Any) -> list[str] | None:
    """`category` coupée sur `<br>` ; `None` si la SEC ne sert rien."""
    text = _text(raw)
    if text is None:
        return None
    parts = [p.strip() for p in _CATEGORY_SEPARATOR.split(text)]
    return [p for p in parts if p] or None


def fiscal_year_end_iso(mmdd: str | None) -> str | None:
    """`MMDD` → `--MM-DD` (date récurrente ISO 8601), `None` si la forme diffère.

    TTAN clôt au `0131` : la fin d'exercice ne se suppose jamais en décembre.
    """
    if mmdd is None:
        return None
    match = _MMDD.match(mmdd)
    if match is None:
        return None
    month, day = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12 or not 1 <= day <= _DAYS_IN_MONTH[month - 1]:
        return None
    return f"--{match.group(1)}-{match.group(2)}"


def listings(tickers: Any, exchanges: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Paires `{ticker, exchange}` : les deux listes de la SEC sont parallèles.

    RIO sert `tickers: [RIO, RTPPF]` et `exchanges: [NYSE, OTC]` — deux places
    pour deux symboles, et non deux places pour un. Si les longueurs diffèrent,
    l'appariement serait deviné : `None` avec sa raison.
    """
    tickers = tickers if isinstance(tickers, list) else []
    exchanges = exchanges if isinstance(exchanges, list) else []
    if len(tickers) != len(exchanges):
        return None, LISTINGS_LENGTH_MISMATCH
    return [
        {"ticker": _text(t), "exchange": _text(e)}
        for t, e in zip(tickers, exchanges)
    ], None


def build_sec_entity(submissions: dict[str, Any]) -> dict[str, Any]:
    """Le bloc servi, depuis l'index `submissions` du CIK de la table. Pur."""
    fye = _text(submissions.get("fiscalYearEnd"))
    pairs, pairs_reason = listings(
        submissions.get("tickers"), submissions.get("exchanges")
    )
    cik = _text(submissions.get("cik"))
    return {
        "source": SOURCE,
        "cik": cik.zfill(10) if cik is not None else None,
        "cik_basis": CIK_BASIS,
        "sic": _text(submissions.get("sic")),
        "sic_description": _text(submissions.get("sicDescription")),
        "filer_category": filer_category(submissions.get("category")),
        "fiscal_year_end": fye,
        "fiscal_year_end_iso": fiscal_year_end_iso(fye),
        "listings": pairs,
        "listings_unavailable_reason": pairs_reason,
        "state_of_incorporation": _text(submissions.get("stateOfIncorporation")),
    }


# --- D309 : le refus d'un CIK sans aucun fait XBRL ----------------------------
#
# Mesure : `docs/phase0/tickers-sans-donnee.md` §6.2. La classe d'un ticker du
# cas A (ADR `F-6EF`, fonds `N-CSR`, Reg A `1-K`, fiducie `10-K` sans XBRL,
# banque sans holding `13F-HR`) se lit dans ses formes déposées : on les NOMME
# au lieu de figer une taxonomie de sept étiquettes qui se périmerait le jour
# où une entité change d'état (54 tickers attendaient leur premier annuel).

ANNUAL_REPORT_FORMS = frozenset(
    {"10-K", "10-K/A", "10-KT", "10-K405", "10-KSB", "20-F", "20-F/A", "40-F", "40-F/A"}
)
FORMS_NAMED = 8


def filed_forms(submissions: dict[str, Any]) -> dict[str, Any]:
    """Nom, formes distinctes (la plus récente d'abord) et dernier rapport annuel. Pur.

    Lu dans `filings.recent`, qui porte au plus les 1 000 derniers dépôts : le
    nombre lu est servi, pour que « aucun rapport annuel » se lise « dans ces
    N dépôts » et non « jamais ».
    """
    recent = (submissions.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    xbrl = recent.get("isXBRL") or []
    distinct: list[str] = []
    last_annual: dict[str, Any] | None = None
    for i, raw in enumerate(forms):
        form = _text(raw)
        if form is None:
            continue
        if form not in distinct:
            distinct.append(form)
        if last_annual is None and form in ANNUAL_REPORT_FORMS:
            flag = xbrl[i] if i < len(xbrl) else None
            last_annual = {
                "form": form,
                "filed": _text(dates[i]) if i < len(dates) else None,
                "is_xbrl": bool(flag) if flag in (0, 1) else None,
            }
    return {
        "entity_name": _text(submissions.get("name")),
        "forms": distinct,
        "filings_read": len(forms),
        "last_annual_report": last_annual,
    }


def no_xbrl_facts_detail(
    symbol: str, cik: str, summary: dict[str, Any] | None, unread_reason: str | None
) -> str:
    """Le `detail` du 404 `no_xbrl_facts_for_cik`. Pur, rien de deviné."""
    name = (summary or {}).get("entity_name")
    named = f" « {name} »" if name else ""
    head = (
        f"{symbol} est dans la table des tickers de la SEC (CIK {cik}{named}), "
        "mais la SEC ne publie AUCUN fait XBRL sous ce CIK : son API "
        "companyfacts répond 404. Ce n'est ni un symbole inconnu, ni une panne, "
        "et aucune série ne peut être bâtie ; les dépôts restent lisibles par "
        "/filings."
    )
    if summary is None:
        return (
            f"{head} L'index des dépôts n'a pas pu être lu ({unread_reason}) : "
            "les formes déposées ne sont pas nommées."
        )
    forms = summary["forms"]
    shown = ", ".join(forms[:FORMS_NAMED])
    more = f" (et {len(forms) - FORMS_NAMED} autres)" if len(forms) > FORMS_NAMED else ""
    seen = (
        f" Formes déposées sous ce CIK, la plus récente d'abord : {shown}{more}."
        if forms
        else " L'index ne porte aucun dépôt."
    )
    annual = summary["last_annual_report"]
    if annual is None:
        tail = (
            f" Et aucun rapport annuel (10-K, 20-F, 40-F) dans les "
            f"{summary['filings_read']} dépôts de l'index."
        )
    else:
        flag = {True: "avec XBRL", False: "sans XBRL", None: "XBRL non indiqué"}[
            annual["is_xbrl"]
        ]
        tail = (
            f" Dernier rapport annuel : {annual['form']} du {annual['filed']}, "
            f"{flag}."
        )
    return head + seen + tail


async def read_filed_forms(
    symbol: str, edgar: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """`(résumé, None)` ou `(None, raison)`. Ne lève jamais : on est déjà dans un refus.

    `get_submissions` partage le cache de 24 h de `/filings` : un ticker dont
    on vient de lire les dépôts ne coûte rien.
    """
    if edgar is None:
        return None, REASON_SOURCE_UNAVAILABLE
    try:
        submissions = await edgar.get_submissions(symbol)
    except TickerNotFoundError:
        return None, REASON_NOT_IN_TABLE
    except DataIncompleteError:
        return None, REASON_EMPTY
    except Exception as e:  # noqa: BLE001 — nommée dans le refus, et au journal
        logger.warning("index des dépôts %s illisible pour le refus D309 : %s", symbol, e)
        return None, REASON_SOURCE_UNAVAILABLE
    if not isinstance(submissions, dict) or not submissions:
        return None, REASON_EMPTY
    return filed_forms(submissions), None


async def read_sec_entity(
    symbol: str, edgar: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)`. Ne lève pas sur les trois refus connus.

    Hors grille US, aucun appel : la SEC ne couvre pas l'émetteur (`AIXA.DE`,
    `6525.T` sortent en `out_of_coverage` sur `/filings`, mesuré). Une classe
    à tiret (`BRK-B`) consulte la table : présente, elle est servie ; absente,
    `not_in_sec_ticker_table` (D19-1). Toute autre exception remonte : un
    défaut inconnu ne se déguise pas en absence.
    """
    if not may_have_sec_cik(symbol):
        return None, REASON_OUT_OF_COVERAGE
    try:
        submissions = await edgar.get_submissions(symbol)
    except TickerNotFoundError:
        return None, REASON_NOT_IN_TABLE
    except SourceUnavailableError as e:
        logger.warning("sec_entity %s : SEC indisponible (%s)", symbol, e.reason)
        return None, REASON_SOURCE_UNAVAILABLE
    except DataIncompleteError:
        return None, REASON_EMPTY
    if not isinstance(submissions, dict) or not submissions:
        return None, REASON_EMPTY
    return build_sec_entity(submissions), None

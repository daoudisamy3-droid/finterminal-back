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

"""Bloc `atm_program` de `/quality` : le programme de vente au fil du marché (R13-1b).

Un programme « at-the-market » (ATM) permet à l'émetteur de vendre des actions
nouvelles en bourse, par petites quantités, sous son étagère. Le bloc ne sert
que des **mentions déposées**, jamais une émission constatée ni un nombre
d'actions : `meaning` le dit.

Deux lignes séparées, jamais additionnées — décision de Daoudi (`#502`,
2026-11-23, option C) :

- `prospectus_supplements` : les suppléments `424B5` de la fenêtre dont le texte
  porte l'expression — les ventes déposées ;
- `registrations` : les enregistrements de l'émetteur (`S-3`, `S-3ASR`, `F-3`,
  `F-3ASR`) qui la portent — le programme annoncé dans l'étagère elle-même.
  Chez RIOT (`S-3ASR` du 2024-08-09) et ARDX (2025-11-03) il n'y a qu'elle.

Lu au plein texte de la SEC (`efts.sec.gov`), **borné** par formes et dates :
mesuré chez MSTR (`docs/phase0/dilution-atm.md` §7), la borne rend 31
suppléments sur les 31 de l'index ; sans borne, R13-0 n'en voyait que 9. Le
compte n'est servi que si chaque requête est complète (`relation` = `eq`,
rendus = total) ; sinon `null` avec sa raison, et les dépôts lus restent listés.
Un `forms` à cinq valeurs rend ce que rendaient les requêtes séparées (§8,
B4) : deux appels par titre, un par phrase.

**Aucun appel si l'index ne porte aucune de ces formes dans la fenêtre** : le
plein texte ne trouve que des dépôts de l'index. C'est le cas courant (EOG,
NVO…), servi en listes vides, comptes à 0.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Any

from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik
from app.services.filing_alerts import filing_url
from app.services.sec_entity import (
    REASON_EMPTY,
    REASON_NOT_IN_TABLE,
    REASON_OUT_OF_COVERAGE,
    REASON_SOURCE_UNAVAILABLE,
)
from app.services.shelf_registration import (
    LIMIT_YEARS,
    REGISTRATION_FORMS,
    _index_complete_for,
    _rows,
    _years_later,
)

logger = logging.getLogger(__name__)

SOURCE = "sec_full_text_search"
MEANING = "mention_of_an_at_the_market_program_not_an_issuance"
#: Les deux expressions de R13-0, guillemets compris (recherche de phrase exacte).
PHRASES = ('"at-the-market"', '"at the market offering"')
SUPPLEMENT_FORM = "424B5"
FORMS = (SUPPLEMENT_FORM, *REGISTRATION_FORMS)
PAGE = 100
MAX_PAGES = 10

REASON_SEARCH_INCOMPLETE = "full_text_search_incomplete"


def _candidates_in_window(index: dict[str, Any], start: date, end: date) -> bool:
    """L'index porte-t-il une des cinq formes (ou son amendement) dans la fenêtre ?"""
    for r in _rows(index):
        if r["form"] and r["form"].split("/")[0] in FORMS and r["filingDate"]:
            if start <= date.fromisoformat(r["filingDate"]) <= end:
                return True
    return False


def build_atm_program(
    pages_by_phrase: list[list[dict[str, Any]]], as_of: date, window_start: date, fallback_cik: str | None
) -> dict[str, Any]:
    """Le bloc servi, depuis les pages brutes de `efts.sec.gov`. Pur."""
    complete = True
    seen: dict[str, dict[str, Any]] = {}
    for pages in pages_by_phrase:
        if not pages:
            continue
        total = (pages[0].get("hits") or {}).get("total") or {}
        hits = [h for p in pages for h in ((p.get("hits") or {}).get("hits") or [])]
        if total.get("relation") != "eq" or len(hits) < int(total.get("value") or 0):
            complete = False
        for h in hits:
            src = h.get("_source") or {}
            adsh = src.get("adsh")
            roots = src.get("root_forms") or []
            if not adsh or not roots or adsh in seen:
                continue
            ciks = src.get("ciks") or [fallback_cik]
            seen[adsh] = {
                "form": src.get("form"),
                "root_form": roots[0],
                "filing_date": src.get("file_date"),
                "accession_number": adsh,
                "url": filing_url(ciks[0], adsh),
            }

    def line(forms: tuple[str, ...]) -> dict[str, Any]:
        filings = sorted(
            (f for f in seen.values() if f["root_form"] in forms),
            key=lambda f: (f["filing_date"] or "", f["accession_number"]), reverse=True,
        )
        return {
            "forms_read": list(forms),
            "count": len(filings) if complete else None,
            "count_unavailable_reason": None if complete else REASON_SEARCH_INCOMPLETE,
            "filings": filings,
        }

    return {
        "source": SOURCE,
        "meaning": MEANING,
        "phrases": list(PHRASES),
        "as_of": as_of.isoformat(),
        "window_start": window_start.isoformat(),
        "search_complete": complete,
        "prospectus_supplements": line((SUPPLEMENT_FORM,)),
        "registrations": line(REGISTRATION_FORMS),
    }


async def _all_pages(edgar: Any, symbol: str, phrase: str, start: str, end: str) -> list[dict[str, Any]]:
    pages: list[dict[str, Any]] = []
    for n in range(MAX_PAGES):
        page = await edgar.search_filings_bounded(symbol, phrase, ",".join(FORMS), start, end, n * PAGE)
        pages.append(page)
        hits = (page.get("hits") or {}) if isinstance(page, dict) else {}
        total = int((hits.get("total") or {}).get("value") or 0)
        if (n + 1) * PAGE >= total or not hits.get("hits"):
            break
    return pages


async def read_atm_program(
    symbol: str, edgar: Any, as_of: date | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)`. Mêmes refus et mêmes raisons que
    `shelf_registration` ; toute autre exception remonte."""
    if not may_have_sec_cik(symbol):
        return None, REASON_OUT_OF_COVERAGE
    day = as_of if as_of is not None else datetime.now(timezone.utc).date()
    start = _years_later(day, -LIMIT_YEARS)
    try:
        index, _ = await edgar.get_submissions_resolved(symbol)
        if not isinstance(index, dict) or not index:
            return None, REASON_EMPTY
        fallback_cik = str(index.get("cik") or "") or None
        if _index_complete_for(index, start) and not _candidates_in_window(index, start, day):
            return build_atm_program([], day, start, fallback_cik), None
        pages_by_phrase = await asyncio.gather(*(
            _all_pages(edgar, symbol, p, start.isoformat(), day.isoformat()) for p in PHRASES))
    except TickerNotFoundError:
        return None, REASON_NOT_IN_TABLE
    except (SourceUnavailableError, RateLimitError) as e:
        # Un 500 passager d'`efts.sec.gov` a été vu le 2026-11-23 sur la requête
        # même qui rend 200 une minute après (§8) : les scores restent servis.
        logger.warning("atm_program %s : SEC indisponible (%s)", symbol, type(e).__name__)
        return None, REASON_SOURCE_UNAVAILABLE
    except DataIncompleteError:
        return None, REASON_EMPTY
    return build_atm_program(list(pages_by_phrase), day, start, fallback_cik), None

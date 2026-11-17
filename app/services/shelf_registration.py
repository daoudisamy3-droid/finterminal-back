"""Bloc `shelf_registration` de `/quality` : l'étagère d'émission en vigueur (R13-1a).

Une étagère (`S-3`, `S-3ASR`, `F-3`, `F-3ASR`) est la **capacité** d'émettre
sans nouvel enregistrement, jamais une émission : EOG en porte une et ses sept
424B de la fenêtre ne contiennent aucune mention d'ATM (`docs/phase0/dilution.md`
§5.1). Le bloc le dit dans `meaning`, et ne sert aucun verdict de dilution.

**Lu sur l'index, sans ouvrir un document** : C1 de R13-0 passe, aucune fenêtre
de 36 mois tronquée sur les dix symboles couverts. L'index est celui de
`/filings` (`get_submissions_resolved`) : XOM dépose ses étagères sous le CIK
déclarant, pas sous celui de la table.

**La limite de trois ans** (17 CFR 230.415(a)(5)) court depuis la date d'effet :

- étagère automatique (`S-3ASR`, `F-3ASR`) : effective au dépôt ;
- sinon : le PREMIER avis `EFFECT` du même numéro de dossier, daté du dépôt ou
  après. Mesuré sur les index réels de DMRC (`tests/fixtures/cik_cinq_familles/`) :
  `S-3` du 2023-06-23, `EFFECT` le 2023-07-19 puis un second le 2026-05-21 sur
  le même dossier (amendement après effet) — le second ne repousse rien. Sans
  avis dans l'index, la limite est `null` avec sa raison, jamais devinée.

Une étagère dont la limite est passée n'est pas servie (EOG : celle de
2021-12-16 a pris fin le 2024-12-16). Un retrait (`RW`) ou un remplacement
avant la limite ne sont pas lus : la limite est une borne haute de validité.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik
from app.services.sec_entity import (
    REASON_EMPTY,
    REASON_NOT_IN_TABLE,
    REASON_OUT_OF_COVERAGE,
    REASON_SOURCE_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

SOURCE = "sec_submissions"
RULE = "17 CFR 230.415(a)(5)"
MEANING = "capacity_to_issue_not_an_issuance"
#: Les formes d'enregistrement retenues par R13-0 §5.4 ; amendements et avis à part.
REGISTRATION_FORMS = ("S-3", "S-3ASR", "F-3", "F-3ASR")
AUTOMATIC_FORMS = frozenset(("S-3ASR", "F-3ASR"))
EFFECT_FORM = "EFFECT"
LIMIT_YEARS = 3

BASIS_AUTOMATIC = "automatic_shelf_effective_on_filing"
BASIS_EFFECT_NOTICE = "effect_notice_same_file_number"
REASON_NO_EFFECT_NOTICE = "no_effect_notice_in_index"


def _years_later(day: date, years: int) -> date:
    """Même jour du mois, `years` plus tard ; un 29 février tombe le 28."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


def _rows(index: dict[str, Any]) -> list[dict[str, Any]]:
    recent = ((index.get("filings") or {}).get("recent")) or {}
    forms = recent.get("form") or []

    def col(name: str, i: int) -> Any:
        values = recent.get(name) or []
        return values[i] if i < len(values) else None

    return [
        {
            "form": forms[i],
            "filingDate": col("filingDate", i),
            "accessionNumber": col("accessionNumber", i),
            "fileNumber": col("fileNumber", i),
        }
        for i in range(len(forms))
    ]


def _index_complete_for(index: dict[str, Any], window_start: date) -> bool:
    """Vrai si aucune page hors de `recent` ne peut porter un dépôt de la fenêtre.

    Une page de `files` sans `filingTo` lisible peut tout couvrir : incomplet.
    """
    for page in ((index.get("filings") or {}).get("files")) or []:
        to = (page or {}).get("filingTo")
        try:
            if date.fromisoformat(str(to)) >= window_start:
                return False
        except ValueError:
            return False
    return True


def build_shelf_registration(index: dict[str, Any], as_of: date) -> dict[str, Any]:
    """Le bloc servi, depuis l'index `submissions` résolu. Pur."""
    window_start = _years_later(as_of, -LIMIT_YEARS)
    rows = [r for r in _rows(index) if r["filingDate"]]
    effects: dict[str, list[str]] = {}
    for r in rows:
        if r["form"] == EFFECT_FORM and r["fileNumber"]:
            effects.setdefault(r["fileNumber"], []).append(r["filingDate"])

    served: list[dict[str, Any]] = []
    for r in rows:
        if r["form"] not in REGISTRATION_FORMS:
            continue
        filed = date.fromisoformat(r["filingDate"])
        if filed > as_of:
            continue
        automatic = r["form"] in AUTOMATIC_FORMS
        if automatic:
            effective, basis = filed, BASIS_AUTOMATIC
        else:
            notices = sorted(d for d in effects.get(r["fileNumber"] or "", []) if d >= r["filingDate"])
            effective = date.fromisoformat(notices[0]) if notices else None
            basis = BASIS_EFFECT_NOTICE if notices else None
        limit = _years_later(effective, LIMIT_YEARS) if effective is not None else None
        in_force = limit >= as_of if limit is not None else filed >= window_start
        if not in_force:
            continue
        served.append({
            "form": r["form"],
            "filing_date": r["filingDate"],
            "file_number": r["fileNumber"],
            "accession_number": r["accessionNumber"],
            "automatic": automatic,
            "effective_date": effective.isoformat() if effective is not None else None,
            "effective_date_basis": basis,
            "three_year_limit": limit.isoformat() if limit is not None else None,
            "three_year_limit_unavailable_reason": None if limit is not None else REASON_NO_EFFECT_NOTICE,
        })
    served.sort(key=lambda r: (r["filing_date"], r["accession_number"] or ""), reverse=True)
    return {
        "source": SOURCE,
        "meaning": MEANING,
        "rule": RULE,
        "forms_read": list(REGISTRATION_FORMS),
        "as_of": as_of.isoformat(),
        "window_start": window_start.isoformat(),
        "index_complete_for_window": _index_complete_for(index, window_start),
        "registrations": served,
    }


async def read_shelf_registration(
    symbol: str, edgar: Any, as_of: date | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)`. Mêmes refus et mêmes raisons que
    `sec_entity` ; toute autre exception remonte."""
    if not may_have_sec_cik(symbol):
        return None, REASON_OUT_OF_COVERAGE
    try:
        index, _ = await edgar.get_submissions_resolved(symbol)
    except TickerNotFoundError:
        return None, REASON_NOT_IN_TABLE
    except SourceUnavailableError as e:
        logger.warning("shelf_registration %s : SEC indisponible (%s)", symbol, e.reason)
        return None, REASON_SOURCE_UNAVAILABLE
    except DataIncompleteError:
        return None, REASON_EMPTY
    if not isinstance(index, dict) or not index:
        return None, REASON_EMPTY
    day = as_of if as_of is not None else datetime.now(timezone.utc).date()
    return build_shelf_registration(index, day), None

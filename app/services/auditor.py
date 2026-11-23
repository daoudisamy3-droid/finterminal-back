"""Bloc `auditor` de `/quality` : l'auditeur et l'attestation du contrôle interne (R12-1).

Lu dans les faits `dei` du dernier rapport annuel d'origine (`10-K`, `20-F`,
`40-F`), **tels que déposés** — jamais par `AuditorInfo` d'edgartools, qui
change trois absences en valeurs (attestation non déposée → `False`,
identifiant → `0`, lieu → `""`) et ne garde que le premier fait
(`docs/phase0/auditeur.md` §0, C2). Ce qui n'est pas déposé sort `null` avec sa
raison.

Ce que la Phase 0 a tranché (32 rapports de 11 émetteurs, §5) :

- **plusieurs auditeurs dans un rapport** : RIO nomme KPMG LLP (Londres, 1118)
  et KPMG (Perth, 1020), chacun dans son contexte XBRL (C4). Les faits sont donc
  regroupés par contexte et `auditors` est toujours une liste — un élément
  pour 10 émetteurs sur 11, deux pour RIO ;
- **le CIK** : XOM, CLBK et DMRC n'ont aucun rapport annuel sous le CIK de la
  table, trois sous le CIK déclarant (C3). Le rapport se choisit dans l'index
  RÉSOLU et se lit avec le CIK de sa LIGNE ; `cik_basis` le dit ;
- **le coût** : `filing.xbrl()` médiane 0,64 s, maximum 2,5 s (C5) — lecture à
  la requête, cachée par accession (un dépôt publié ne change plus).

Un cabinet se compare par `firm_id` (identifiant PCAOB), jamais par son nom :
RS écrit « KPMG LLP » avec ou sans espace insécable (A4). Un changement
d'auditeur se date par le 8-K 4.01, déjà servi par `ticker_filing_alerts`.
"""

from __future__ import annotations

import logging
from typing import Any

from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik
from app.services import cik_resolution, governance
from app.services.sec_entity import (
    REASON_EMPTY,
    REASON_NOT_IN_TABLE,
    REASON_OUT_OF_COVERAGE,
    REASON_SOURCE_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

SOURCE = "sec_xbrl_dei"
#: Les formes annuelles de la Phase 0 (§1) ; les `/A` ne sont pas lus.
ANNUAL_FORMS = ("10-K", "20-F", "40-F")
NAME, LOCATION, FIRM_ID, ICFR = (
    "AuditorName", "AuditorLocation", "AuditorFirmId", "IcfrAuditorAttestationFlag")
ELEMENTS = (NAME, LOCATION, FIRM_ID, ICFR)

CIK_BASIS_TABLE = "company_tickers_table"
CIK_BASIS_REPORTING = "reporting_cik"

# Raisons d'un bloc `null`, en plus de celles de `sec_entity`.
REASON_NO_ANNUAL_REPORT = "no_annual_report_filed"
REASON_OUTSIDE_RECENT = "annual_report_outside_recent_index"
REASON_NO_XBRL = "no_xbrl_in_report"
REASON_UNREADABLE = "report_unreadable"

# Raisons d'un champ `null` dans un bloc servi.
REASON_NOT_FILED = "not_filed"
REASON_CONFLICTING = "conflicting_values"
REASON_UNREADABLE_VALUE = "unreadable_value"

_TRUE = frozenset(("true", "1"))
_FALSE = frozenset(("false", "0"))


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def select_annual_report(index: dict[str, Any]) -> dict[str, Any] | None:
    """Le dernier rapport annuel d'origine de `recent`, avec le CIK de sa ligne. Pur.

    `recent` est trié du plus récent au plus ancien, fusionné compris.
    """
    recent = ((index.get("filings") or {}).get("recent")) or {}
    forms = recent.get("form") or []

    def col(name: str, i: int) -> Any:
        values = recent.get(name) or []
        return values[i] if i < len(values) else None

    for i, form in enumerate(forms):
        if str(form).strip().upper() not in ANNUAL_FORMS:
            continue
        accession = _text(col("accessionNumber", i))
        if accession is None:
            continue
        line_cik = cik_resolution.row_cik(recent, accession)
        cik = line_cik if line_cik is not None else _text(index.get("cik"))
        return {
            "form": str(form).strip().upper(),
            "filing_date": _text(col("filingDate", i)),
            "report_date": _text(col("reportDate", i)),
            "accession_number": accession,
            "cik": cik.zfill(10) if cik is not None else None,
        }
    return None


def _icfr(values: list[str]) -> tuple[bool | None, str | None]:
    if not values:
        return None, REASON_NOT_FILED
    read = set()
    for v in values:
        low = v.lower()
        if low in _TRUE:
            read.add(True)
        elif low in _FALSE:
            read.add(False)
        else:
            return None, REASON_UNREADABLE_VALUE
    if len(read) > 1:
        return None, REASON_CONFLICTING
    return read.pop(), None


def build_auditor(
    report: dict[str, Any], facts: list[dict[str, Any]], mapped_cik: Any
) -> dict[str, Any]:
    """Le bloc servi, depuis les faits des quatre éléments du rapport. Pur.

    `facts` : `{element, value, context}` tels que lus dans l'instance.
    """
    by_context: dict[str, dict[str, str | None]] = {}
    icfr_values: list[str] = []
    for f in facts:
        element, value = f.get("element"), _text(f.get("value"))
        if element not in ELEMENTS or value is None:
            continue
        if element == ICFR:
            if value not in icfr_values:
                icfr_values.append(value)
            continue
        entry = by_context.setdefault(
            str(f.get("context")), {"name": None, "firm_id": None, "location": None})
        field = {NAME: "name", FIRM_ID: "firm_id", LOCATION: "location"}[element]
        entry[field] = entry[field] or value
    auditors: list[dict[str, str | None]] = []
    for entry in by_context.values():
        if entry not in auditors:
            auditors.append(entry)
    icfr, icfr_reason = _icfr(icfr_values)
    mapped = _text(mapped_cik)
    same = mapped is not None and report.get("cik") == mapped.zfill(10)
    return {
        "source": SOURCE,
        "report": {
            **report,
            "edgar_url": governance.edgar_index_url(report.get("cik"), report["accession_number"]),
        },
        "cik_basis": CIK_BASIS_TABLE if same else CIK_BASIS_REPORTING,
        "auditors": auditors,
        "auditors_unavailable_reason": None if auditors else REASON_NOT_FILED,
        "icfr_auditor_attestation": icfr,
        "icfr_auditor_attestation_unavailable_reason": icfr_reason,
    }


async def read_auditor(symbol: str, edgar: Any) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)`. Mêmes refus que `sec_entity` pour
    l'index ; toute autre exception remonte."""
    if not may_have_sec_cik(symbol):
        return None, REASON_OUT_OF_COVERAGE
    try:
        index, _ = await edgar.get_submissions_resolved(symbol)
    except TickerNotFoundError:
        return None, REASON_NOT_IN_TABLE
    except SourceUnavailableError as e:
        logger.warning("auditor %s : SEC indisponible (%s)", symbol, e.reason)
        return None, REASON_SOURCE_UNAVAILABLE
    except DataIncompleteError:
        return None, REASON_EMPTY
    if not isinstance(index, dict) or not index:
        return None, REASON_EMPTY
    report = select_annual_report(index)
    if report is None:
        if governance.has_extra_pages(index):
            return None, REASON_OUTSIDE_RECENT
        return None, REASON_NO_ANNUAL_REPORT
    try:
        read = await edgar.get_auditor_facts(symbol, report)
    except SourceUnavailableError as e:
        logger.warning("auditor %s : lecture XBRL indisponible (%s)", symbol, e.reason)
        return None, REASON_SOURCE_UNAVAILABLE
    if read.get("unavailable_reason") is not None:
        return None, read["unavailable_reason"]
    return build_auditor(report, read.get("facts") or [], index.get("cik")), None

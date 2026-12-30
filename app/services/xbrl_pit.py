"""Les fondamentaux d'un émetteur TELS QUE CONNUS à une date passée (R121-1).

Logique PURE : aucun réseau, le fetch vit dans `app/services/edgar.py`.

La règle, mesurée à R121-0 (`docs/phase0/r121-pit-companyfacts.md`)
---------------------------------------------------------------------
Un fait est connu à la date X si et seulement si sa date de dépôt `filed` est
≤ X. Les companyfacts gardent un fait autant de fois qu'il a été déposé, avec
la valeur DE CE DÉPÔT (C1) : RIO, résultat 2021 = 22 575 M$ dans le 20-F de
2022, 22 597 M$ dans celui de 2024. Et `filed` est la `filingDate` de l'index
SEC, 29 rapports sur 29 (C3) ; un rapport accepté le soir prend la date du
lendemain, donc la règle peut retarder un chiffre de quelques heures, jamais
l'avancer.

Pas de table : on filtre le payload companyfacts que `EdgarService` lit déjà,
puis on le passe à `xbrl_facts.extract_fundamentals`, le même extracteur que
`/fundamentals/long`. **La balise se choisit donc par exercice**, parmi la
chaîne de chaque concept — le piège de C2 (BSX : `Revenues` s'arrête en 2016,
une balise unique servait 9 076 M$ pour 2022) ne peut pas se reproduire.

Rien de connu à X : une raison nommée, jamais un vide
-----------------------------------------------------
L'absence de chiffre n'a pas une cause mais deux (C5) : l'émetteur n'avait
encore déposé aucun rapport annuel (`not_yet_public`), ou il en avait déposé
un que cette source ne lit pas, le XBRL étant entré progressivement — RIO n'a
aucun 20-F en XBRL avant 2019 (`before_xbrl`). Seul l'index des dépôts de la
SEC tranche ; ses pages anciennes ne sont pas lues, d'où
`index_does_not_reach_date` quand la page récente ne remonte pas jusqu'à X.
"""

from __future__ import annotations

from typing import Any

from app.services import xbrl_facts

# Raisons d'une réponse sans aucun rapport annuel connu à la date.
NOT_YET_PUBLIC = "not_yet_public"
BEFORE_XBRL = "before_xbrl"
INDEX_DOES_NOT_REACH_DATE = "index_does_not_reach_date"
INDEX_UNAVAILABLE = "index_unavailable"

# Raison d'un concept vide alors que des rapports annuels étaient connus.
NOT_REPORTED_BY_DATE = "not_reported_by_date"

# Comparaison d'un point connu à X avec le même exercice aujourd'hui.
SAME = "same"
REVISED = "revised"
ABSENT_TODAY = "absent_today"

# Mesuré au format servi sur dix émetteurs du bulk (JPM, BAC, GE, Toyota…) :
# 31 Ko au pire à 3 exercices, 75 Ko à 10, sous le plafond MCP de 200 Ko ;
# 0,3 s de calcul au plus. `python -m scripts.measure_r121_1_taille`.
DEFAULT_YEARS = 3
MAX_YEARS = 10


def facts_as_of(facts: dict[str, Any] | None, as_of: str) -> dict[str, Any]:
    """Copie du payload où ne restent que les lignes déposées au plus tard à `as_of`.

    Toutes les taxonomies sont filtrées, `dei` compris : un fait de page de
    garde déposé après X n'était pas plus connu qu'un autre. Une ligne sans
    `filed` n'est datée de rien, donc pas connue.
    """
    payload = facts if isinstance(facts, dict) else {}
    kept: dict[str, Any] = {}
    for taxonomy, nodes in (payload.get("facts") or {}).items():
        out_nodes: dict[str, Any] = {}
        for tag, node in (nodes or {}).items():
            units = {}
            for unit, rows in ((node or {}).get("units") or {}).items():
                known = [r for r in rows or () if str(r.get("filed") or "~") <= as_of]
                if known:
                    units[unit] = known
            if units:
                out_nodes[tag] = {**node, "units": units}
        if out_nodes:
            kept[taxonomy] = out_nodes
    return {**payload, "facts": kept}


def annual_reports(facts: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Rapports annuels portés par le payload, un par accession, du plus ancien
    au plus récent."""
    seen: dict[str, dict[str, Any]] = {}
    for taxonomy in xbrl_facts.SUPPORTED_TAXONOMIES:
        for node in (xbrl_facts._facts_of(facts).get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    accn = row.get("accn")
                    if not accn or not row.get("filed") or not xbrl_facts._is_annual_report(row):
                        continue
                    if accn not in seen:
                        seen[accn] = {
                            "accn": accn,
                            "form": xbrl_facts._form_of(row),
                            "filed": row["filed"],
                        }
    return sorted(seen.values(), key=lambda r: (r["filed"], r["accn"]))


def _accession_index(facts: dict[str, Any] | None) -> dict[tuple[str, str, str, str], str]:
    """(taxonomie, balise, dépôt, fin) → accession, sur les rapports annuels.

    `series_for_tag` ne garde pas l'accession ; un même jour de dépôt, une
    balise et une fin de période désignent un seul rapport annuel. Deux
    accessions le même jour (un rapport et son amendement) : la plus grande,
    l'ordre de la SEC.
    """
    index: dict[tuple[str, str, str, str], str] = {}
    for taxonomy in xbrl_facts.SUPPORTED_TAXONOMIES:
        for tag, node in (xbrl_facts._facts_of(facts).get(taxonomy) or {}).items():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    if not xbrl_facts._is_annual_report(row) or not row.get("accn"):
                        continue
                    key = (taxonomy, tag, str(row.get("filed")), str(row.get("end")))
                    if key not in index or row["accn"] > index[key]:
                        index[key] = row["accn"]
    return index


def reason_without_report(submissions: Any, as_of: str) -> str:
    """Pourquoi aucun rapport annuel n'est connu à `as_of`, selon l'index SEC.

    Lu sur `recent` : les pages anciennes (`files`) ne sont pas téléchargées.
    Un rapport annuel daté ≤ X dans l'index → `before_xbrl`. Aucun, et l'index
    est complet (pas de page ancienne) ou sa page récente remonte avant X →
    `not_yet_public`. Sinon on ne sait pas, et on le dit.
    """
    filings = submissions.get("filings") if isinstance(submissions, dict) else None
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return INDEX_UNAVAILABLE
    forms = recent.get("form")
    dates = recent.get("filingDate")
    if not isinstance(forms, list) or not isinstance(dates, list) or len(forms) != len(dates):
        return INDEX_UNAVAILABLE
    for form, filed in zip(forms, dates):
        if str(form).strip().upper() in xbrl_facts.ANNUAL_REPORT_FORMS and str(filed) <= as_of:
            return BEFORE_XBRL
    complete = not filings.get("files")
    oldest = min((str(d) for d in dates), default=None)
    if complete or (oldest is not None and oldest <= as_of):
        return NOT_YET_PUBLIC
    return INDEX_DOES_NOT_REACH_DATE


def _point(row: dict[str, Any], accn: str | None) -> dict[str, Any]:
    return {
        "fiscal_year": row["year"],
        "end": row.get("end"),
        "value": row.get("value"),
        "filed": row.get("filed"),
        "accn": accn,
        "form": row.get("form"),
        "tag_used": row.get("tag_used"),
        "taxonomy": row.get("taxonomy"),
    }


def _accn_of(index: dict[tuple[str, str, str, str], str], row: dict[str, Any]) -> str | None:
    return index.get(
        (str(row.get("taxonomy")), str(row.get("tag_used")), str(row.get("filed")), str(row.get("end")))
    )


def build(
    facts: dict[str, Any] | None,
    as_of: str,
    years: int = DEFAULT_YEARS,
    today: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Corps de la réponse point-in-time.

    `today` : `extract_fundamentals(facts)` quand l'appelant l'a déjà ; sinon
    il est calculé ici. Chaque point connu à X porte, pour le même exercice,
    ce qu'on sert aujourd'hui (`today_status`, et `today` seulement quand le
    chiffre a changé ou a disparu).
    """
    known_facts = facts_as_of(facts, as_of)
    known = xbrl_facts.extract_fundamentals(known_facts)
    if today is None:
        today = xbrl_facts.extract_fundamentals(facts)
    index = _accession_index(facts)

    reports = annual_reports(facts)
    known_reports = [r for r in reports if r["filed"] <= as_of]
    later_reports = [r for r in reports if r["filed"] > as_of]

    concepts: dict[str, Any] = {}
    with_data = 0
    for name, block in known["concepts"].items():
        today_by_year = {
            row["year"]: row for row in (today["concepts"].get(name) or {}).get("series") or ()
        }
        points = []
        for row in block["series"][:years]:
            point = _point(row, _accn_of(index, row))
            now = today_by_year.get(row["year"])
            if now is None:
                point["today_status"] = ABSENT_TODAY
                point["today"] = None
            elif now.get("value") == row.get("value"):
                point["today_status"] = SAME
                point["today"] = None
            else:
                point["today_status"] = REVISED
                point["today"] = {
                    "value": now.get("value"),
                    "filed": now.get("filed"),
                    "accn": _accn_of(index, now),
                    "form": now.get("form"),
                    "tag_used": now.get("tag_used"),
                }
            points.append(point)
        if points:
            with_data += 1
        concepts[name] = {
            "unit": block["unit"],
            "period_type": block["period_type"],
            "points": points,
            "reason": None if points else (NOT_REPORTED_BY_DATE if known_reports else None),
        }

    return {
        "entity_name": known.get("entity_name") or today.get("entity_name"),
        "cik": known.get("cik") or today.get("cik"),
        "as_of": as_of,
        "rule": "filed <= as_of",
        "taxonomy": known.get("taxonomy") if known_reports else None,
        "currency": known.get("currency") if known_reports else None,
        "annual_reports_known": len(known_reports),
        "last_annual_report_known": known_reports[-1] if known_reports else None,
        "next_annual_report": later_reports[0] if later_reports else None,
        "reason": None,
        "concepts": concepts,
        "coverage": {
            "concepts_requested": len(concepts),
            "concepts_with_data": with_data,
            "years_requested": years,
        },
    }

"""Douze mois glissants d'un poste de flux, depuis les dépôts SEC (D228).

Logique PURE stdlib, comme `xbrl_quarters`. La règle :

    douze mois = dernier exercice + cumul de l'année en cours
                 − même cumul un an plus tôt

Aucun quatrième trimestre n'est calculé : `xbrl_quarters` l'a refusé sur mesure
(89 % de concordance). Ici les trois termes sont publiés tels quels, et la
fenêtre n'est servie que PROUVÉE : même balise, cumuls contigus à l'exercice,
comparatif lu dans le même dépôt et égal à celui d'origine. Sinon `value` est
`null` et `reason` dit pourquoi ; l'exercice reste servi ailleurs, sous son nom.
Mesure : `docs/phase0/multiple-douze-mois.md`.
"""

from __future__ import annotations

from typing import Any

from app.services import xbrl_facts
from app.services.xbrl_quarters import (
    NINE,
    QUARTER,
    STRICT_FORMS,
    _d,
    _days,
    _follows,
    _form,
    _in,
    _near,
    _usd_rows,
    at_scale,
    concordant,
)

#: Les postes que lisent P/E, P/FCF et EV/EBITDA.
TTM_CONCEPTS: tuple[str, ...] = (
    "net_income",
    "operating_cash_flow",
    "capex",
    "operating_income",
    "depreciation_amortization",
)

#: Durée d'un cumul depuis la clôture, sans trou entre trois, six et neuf mois :
#: 12, 16, 24 et 36 semaines chez PepsiCo, Domino's ou Kroger (D234). Les
#: fourchettes de `xbrl_quarters` les sautaient, et la fenêtre d'avant passait
#: pour la dernière. `docs/phase0/cumuls-douze-semaines.md`.
YEAR_TO_DATE = (QUARTER[0], NINE[1])
#: Écart de durée toléré entre les deux cumuls (exercices de 52/53 semaines).
SAME_LENGTH_DAYS = 10

# Bases d'une fenêtre servie.
ROLLED = "fiscal_year_plus_current_minus_prior_year_to_date"
FISCAL_YEAR = "fiscal_year_is_the_latest_report"

# Raisons d'une fenêtre refusée.
NO_FISCAL_YEAR = "no_fiscal_year_value"
NOT_US_GAAP_USD = "not_us_gaap_usd"
INTERIM_MISSING = "latest_interim_not_published_under_same_tag"
COMPARATIVE_MISSING = "prior_year_to_date_not_in_same_filing"
COMPARATIVE_RESTATED = "prior_year_to_date_restated"
SCALE = "year_to_date_at_a_thousand_scale"


def _year_to_date(rows: list[dict[str, Any]], year_end: str) -> list[dict[str, Any]]:
    """Cumuls 10-Q stricts qui commencent au lendemain de la clôture."""
    return [
        r for r in rows
        if _form(r) in STRICT_FORMS
        and _in(_days(r), YEAR_TO_DATE)
        and _follows(year_end, r["start"])
    ]


def _latest(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return max(rows, key=lambda r: (str(r["end"]), str(r.get("filed")), str(r.get("accn"))))


def latest_interim_end(facts: dict[str, Any] | None, year_end: str) -> str | None:
    """Dernière fin de trimestre déposée depuis la clôture, tous postes confondus."""
    ends = [
        str(r["end"])[:10]
        for name in (*TTM_CONCEPTS, "revenues", "pretax_income")
        for tag in xbrl_facts.CONCEPTS[name].usgaap
        for r in _year_to_date(_usd_rows(facts, tag), year_end)
    ]
    return max(ends, default=None)


def trailing_concept(
    facts: dict[str, Any] | None, year: dict[str, Any] | None, interim_end: str | None
) -> dict[str, Any]:
    """Un poste sur douze mois. `year` est le point annuel servi (`series[0]`)."""
    if year is None:
        return {"value": None, "end": None, "basis": None, "reason": NO_FISCAL_YEAR}
    tag, year_end = year["tag_used"], str(year["end"])[:10]
    out: dict[str, Any] = {
        "value": None, "end": interim_end or year_end, "basis": None, "reason": None,
        "tag": tag, "fiscal_year_end": year_end,
    }
    if interim_end is None:
        return {**out, "value": year["value"], "basis": FISCAL_YEAR}

    rows = _usd_rows(facts, tag)
    current = [r for r in _year_to_date(rows, year_end) if _near(r["end"], interim_end)]
    if not current:
        return {**out, "reason": INTERIM_MISSING}
    now = _latest(current)
    # Le cumul d'il y a un an commence avec l'exercice et dure autant.
    starts = [
        r["start"] for r in rows
        if _near(r["end"], year_end) and xbrl_facts._is_annual_duration(r)
    ]
    prior = [
        r for r in rows
        if any(_near(r["start"], s) for s in starts)
        and abs(_days(r) - _days(now)) <= SAME_LENGTH_DAYS
    ]
    same = [r for r in prior if r.get("accn") == now.get("accn")]
    if not same:
        return {**out, "reason": COMPARATIVE_MISSING}
    before = _latest(same)
    value, comparative = float(now["val"]), float(before["val"])
    original = [
        r for r in prior
        if _form(r) in STRICT_FORMS and str(r.get("filed")) < str(year["filed"])
    ]
    if original and not concordant(float(_latest(original)["val"]), comparative):
        return {**out, "reason": COMPARATIVE_RESTATED}
    if at_scale(value, comparative):
        return {**out, "reason": SCALE}
    return {
        **out,
        "value": year["value"] + value - comparative,
        "basis": ROLLED,
        "end": str(now["end"])[:10],
        "fiscal_year_value": year["value"],
        "year_to_date": value,
        "prior_year_to_date": comparative,
        "filed": now.get("filed"),
        "accn": now.get("accn"),
    }


def extract_trailing(
    facts: dict[str, Any] | None, taxonomy: str | None, currency: str | None,
    concepts: dict[str, Any],
) -> dict[str, Any]:
    """Les cinq postes, arrêtés au même jour. `concepts` est le bloc annuel servi."""
    if taxonomy != xbrl_facts.USGAAP or currency != "USD":
        return {"end": None, "reason": NOT_US_GAAP_USD, "concepts": {}}
    years = {n: (concepts[n]["series"] or [None])[0] for n in TTM_CONCEPTS}
    year_end = max((str(y["end"])[:10] for y in years.values() if y), default=None)
    if year_end is None:
        return {"end": None, "reason": NO_FISCAL_YEAR, "concepts": {}}
    interim_end = latest_interim_end(facts, year_end)
    out = {}
    for name, year in years.items():
        # Un poste muet au dernier exercice ne prête pas celui d'avant.
        if year and abs((_d(year["end"]) - _d(year_end)).days) > SAME_LENGTH_DAYS:
            year = None
        out[name] = trailing_concept(facts, year, interim_end)
    return {"end": interim_end or year_end, "reason": None, "concepts": out}

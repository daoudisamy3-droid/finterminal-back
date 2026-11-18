"""Simulateur d'objectif — valeur future, versement mensuel, durée. Module pur.

Décisions et mesures : `docs/phase0/simulateur-objectif.md` (R64-0). Ce que le
module en reprend :

- les trois formules d'Excel (FV, PMT, NPER), convention de signe d'Excel EN
  INTERNE (l'argent qui sort est négatif) ; les montants servis sont positifs ;
- `(1+r)^n − 1` s'écrit `expm1(n·log1p(r))` (C3) : l'écriture naïve perd 92 %
  de la valeur à 1e-16 par période ;
- le taux saisi est un taux annuel EFFECTIF, converti en taux mensuel
  équivalent `(1+a)^(1/12) − 1` (C4 : `taux/12` promet jusqu'à 9,66 % de plus
  à 10 % sur 30 ans). La valeur à la convention d'Exceljet (`taux/12`) est
  servie à côté, comme TÉMOIN, avec l'écart ;
- aucun taux par défaut, aucune durée négative, aucun `NaN` : un nombre fini
  ou `null` avec une raison nommée.

Ni impôt, ni frais, ni inflation : le rendement est une hypothèse de celui qui
le saisit, jamais une prévision.
"""

from __future__ import annotations

import math
from typing import Any

MIN_MONTHS = 1
MAX_MONTHS = 1200
# ]−99 % ; 100 %], comme le MIRR du dépôt.
MIN_RATE_PCT_EXCLUSIVE = -99.0
MAX_RATE_PCT = 100.0

SOLVES = ("fv", "pmt", "nper")
TIMINGS = {"end": 0, "begin": 1}

REASON_ALREADY = "goal_already_reached"
REASON_UNREACHABLE = "goal_unreachable"
REASON_BEYOND = "beyond_max_months"

# Tolérance pour « atteint à la période k » : celle de C2 (1e-9 relatif).
_CEIL_TOL = 1e-9

CONVENTIONS = {
    "effective": "taux annuel effectif saisi, converti en taux mensuel équivalent (1+a)^(1/12) − 1",
    "exceljet": "taux annuel divisé par 12, la convention des exemples d'Exceljet : sert de témoin",
}
NOT_INCLUDED = ["impôt", "frais", "inflation"]


def monthly_rate(annual_pct: float, convention: str) -> float:
    """Taux mensuel d'un taux annuel saisi en pour cent."""
    a = annual_pct / 100.0
    if convention == "exceljet":
        return a / 12.0
    return math.expm1(math.log1p(a) / 12.0)


def _gm1(r: float, n: float) -> tuple[float, float]:
    """((1+r)^n, (1+r)^n − 1) par expm1/log1p."""
    lg = n * math.log1p(r)
    return math.exp(lg), math.expm1(lg)


def _fv(r: float, n: int, pmt: float, pv: float, t: int) -> float:
    if r == 0:
        return -(pv + pmt * n)
    g, gm1 = _gm1(r, n)
    return -(pv * g + pmt * (1.0 + r * t) * gm1 / r)


def _pmt(r: float, n: int, pv: float, fv: float, t: int) -> float:
    if r == 0:
        return -(pv + fv) / n
    g, gm1 = _gm1(r, n)
    return -(pv * g + fv) * r / ((1.0 + r * t) * gm1)


def _nper(r: float, pmt: float, pv: float, fv: float, t: int) -> float | None:
    """Mois fractionnaires ; `None` là où Excel rend #NUM!."""
    if r == 0:
        if pmt == 0:
            return None
        return -(pv + fv) / pmt
    q = pmt * (1.0 + r * t)
    num, den = q - fv * r, q + pv * r
    if den == 0 or num / den <= 0:
        return None
    return math.log(num / den) / math.log1p(r)


def _nper_served(r: float, contribution: float, present: float, target: float, t: int) -> dict[str, Any]:
    """Durée en mois, ou `null` nommé. Jamais négative.

    Le solde de départ se compare à l'objectif AVANT la formule : sous un taux
    négatif, le signe d'Excel lu comme « déjà atteint » inversait les deux
    raisons (mesuré en Phase 0, 4 cellules sur 144).
    """
    if present >= target:
        return {"months_exact": None, "months_whole": None, "unavailable_reason": REASON_ALREADY}
    x = _nper(r, -contribution, -present, target, t)
    if x is None or not math.isfinite(x) or x <= 0:
        return {"months_exact": None, "months_whole": None, "unavailable_reason": REASON_UNREACHABLE}
    # Arrondi AU-DESSUS (Exceljet : au plus proche, l'objectif reste court).
    whole = max(MIN_MONTHS, math.ceil(x - _CEIL_TOL * max(1.0, x)))
    if whole > MAX_MONTHS:
        return {"months_exact": None, "months_whole": None, "unavailable_reason": REASON_BEYOND}
    return {"months_exact": x, "months_whole": whole, "unavailable_reason": None}


def _gap(witness: float | None, effective: float | None) -> dict[str, Any]:
    if witness is None or effective is None:
        return {"gap_eur": None, "gap_pct": None}
    gap = witness - effective
    return {"gap_eur": gap, "gap_pct": (gap / effective * 100.0) if effective != 0 else None}


def _solve_one(
    solve: str,
    convention: str,
    annual_pct: float,
    t: int,
    present: float,
    contribution: float | None,
    target: float | None,
    months: int | None,
) -> dict[str, Any]:
    r = monthly_rate(annual_pct, convention)
    if solve == "fv":
        # Signes d'Excel : départ et versement SORTENT (négatifs), la valeur
        # future revient positive.
        value = _fv(r, months, -contribution, -present, t)  # type: ignore[arg-type]
        paid = present + contribution * months  # type: ignore[operator]
        return {"future_value_eur": value, "total_paid_in_eur": paid, "growth_eur": value - paid}
    if solve == "pmt":
        return {"monthly_contribution_eur": -_pmt(r, months, -present, target, t)}  # type: ignore[arg-type]
    return _nper_served(r, contribution, present, target, t)  # type: ignore[arg-type]


def simulate(
    solve: str,
    annual_rate_pct: float,
    *,
    present_value: float = 0.0,
    monthly_contribution: float | None = None,
    target_value: float | None = None,
    months: int | None = None,
    timing: str = "end",
) -> dict[str, Any]:
    """Résout UNE des trois grandeurs à partir des autres.

    Lève `ValueError` (message nommant le paramètre) sur une entrée hors borne
    ou manquante : la route en fait un 422.
    """
    if solve not in SOLVES:
        raise ValueError(f"solve doit valoir {', '.join(SOLVES)}")
    if timing not in TIMINGS:
        raise ValueError("timing doit valoir end ou begin")
    for name, v in (
        ("annual_rate_pct", annual_rate_pct),
        ("present_value", present_value),
        ("monthly_contribution", monthly_contribution),
        ("target_value", target_value),
    ):
        if v is not None and not math.isfinite(v):
            raise ValueError(f"{name} doit être un nombre fini")
    if not (MIN_RATE_PCT_EXCLUSIVE < annual_rate_pct <= MAX_RATE_PCT):
        raise ValueError("annual_rate_pct doit être dans ]-99 ; 100]")
    if present_value < 0:
        raise ValueError("present_value ne peut pas être négatif")
    if monthly_contribution is not None and monthly_contribution < 0:
        raise ValueError("monthly_contribution ne peut pas être négatif")
    if target_value is not None and target_value <= 0:
        raise ValueError("target_value doit être positif")
    if months is not None and not (MIN_MONTHS <= months <= MAX_MONTHS):
        raise ValueError(f"months doit être entre {MIN_MONTHS} et {MAX_MONTHS}")

    needs = {
        "fv": {"monthly_contribution": monthly_contribution, "months": months},
        "pmt": {"target_value": target_value, "months": months},
        "nper": {"monthly_contribution": monthly_contribution, "target_value": target_value},
    }[solve]
    missing = [k for k, v in needs.items() if v is None]
    if missing:
        raise ValueError(f"solve={solve} exige {', '.join(missing)}")

    t = TIMINGS[timing]
    eff = _solve_one(solve, "effective", annual_rate_pct, t, present_value, monthly_contribution, target_value, months)
    wit = _solve_one(solve, "exceljet", annual_rate_pct, t, present_value, monthly_contribution, target_value, months)

    witness: dict[str, Any] = {"convention": "exceljet", "monthly_rate_pct": monthly_rate(annual_rate_pct, "exceljet") * 100.0}
    if solve == "fv":
        witness.update({"future_value_eur": wit["future_value_eur"]})
        witness.update(_gap(wit["future_value_eur"], eff["future_value_eur"]))
    elif solve == "pmt":
        witness.update({"monthly_contribution_eur": wit["monthly_contribution_eur"]})
        witness.update(_gap(wit["monthly_contribution_eur"], eff["monthly_contribution_eur"]))
        # Un versement négatif : le départ, une fois grossi, atteint seul l'objectif (1 000 € à 15 % pendant 100 ans). Servi avec
        # son signe et nommé, jamais ramené à zéro.
        eff["start_alone_reaches_target"] = eff["monthly_contribution_eur"] < 0
    else:
        witness.update({"months_whole": wit["months_whole"], "months_exact": wit["months_exact"], "unavailable_reason": wit["unavailable_reason"]})
        both = eff["months_whole"] is not None and wit["months_whole"] is not None
        witness["gap_months"] = (wit["months_whole"] - eff["months_whole"]) if both else None

    return {
        "solve": solve,
        "inputs": {
            "annual_rate_pct": annual_rate_pct,
            "present_value_eur": present_value,
            "monthly_contribution_eur": monthly_contribution,
            "target_value_eur": target_value,
            "months": months,
            "timing": timing,
        },
        "result": {"convention": "effective", "monthly_rate_pct": monthly_rate(annual_rate_pct, "effective") * 100.0, **eff},
        "witness": witness,
        "conventions": CONVENTIONS,
        "not_included": NOT_INCLUDED,
        "hypothesis": "le rendement est une hypothèse saisie, jamais une prévision ni un taux proposé",
        "shape_version": 1,
    }

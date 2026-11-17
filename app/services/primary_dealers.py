"""Positions nettes des primary dealers (NY Fed, FR 2004) — le calcul, sans réseau.

Client : `app/services/nyfed.py`. Décision : `docs/phase0/primary-dealers.md`
(R55-0). Même séparation que `cot_positioning` / `cftc`.

Ce qui est servi, et pourquoi
-----------------------------
- **Rupture `SBN2024` seule** (depuis le 2024-07-03). L'API rend sous les
  mêmes identifiants les semaines antérieures (depuis 2013), mais la NY Fed
  coupe ses séries à chaque révision du formulaire (2015, 2022, 2024) : on ne
  raboute pas. Le percentile porte donc sur la rupture, et sa fenêtre est
  servie avec lui (123 semaines au 2026-11-04).
- **Le total Trésor se sert « y compris TIPS »**, jamais sous le libellé de la
  NY Fed (« hors TIPS »). Mesuré à R55-0 §5.1 : `PDPOSGST-TOT` est égal à
  bills + sept tranches de coupons + taux variable + quatre tranches de TIPS,
  **123 semaines sur 123 à 0 M$** ; sans les TIPS, 0 sur 123. L'identité se
  revérifie sur la semaine servie : si elle casse, `decomposes_total: false`
  et l'écart est nommé — les tranches restent des lignes, jamais une
  décomposition affirmée.
- Une valeur non numérique est `None`, jamais `0`, et sort du percentile.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

SERIES_BREAK = "SBN2024"
BREAK_START = "2024-07-03"
# R55-0 §5.1 : l'identité tient à 0 M$ ; 2 M$ couvrent un arrondi de la source.
IDENTITY_TOL_MUSD = 2.0


@dataclass(frozen=True)
class Line:
    keyid: str  # identifiant NY Fed, lu dans `/api/pd/list/timeseries.json`
    key: str
    label: str
    group: str
    component_of_total: bool = False


TOTAL_KEYID = "PDPOSGST-TOT"

LINES: tuple[Line, ...] = (
    Line(TOTAL_KEYID, "treasury_total_incl_tips", "Trésor, total y compris TIPS", "treasury"),
    Line("PDPOSGS-B", "treasury_bills", "Trésor, bills", "treasury", True),
    Line("PDPOSGSC-L2", "treasury_coupons_le2y", "Trésor, coupons ≤ 2 ans", "treasury", True),
    Line("PDPOSGSC-G2L3", "treasury_coupons_2_3y", "Trésor, coupons 2 à 3 ans", "treasury", True),
    Line("PDPOSGSC-G3L6", "treasury_coupons_3_6y", "Trésor, coupons 3 à 6 ans", "treasury", True),
    Line("PDPOSGSC-G6L7", "treasury_coupons_6_7y", "Trésor, coupons 6 à 7 ans", "treasury", True),
    Line("PDPOSGSC-G7L11", "treasury_coupons_7_11y", "Trésor, coupons 7 à 11 ans", "treasury", True),
    Line("PDPOSGSC-G11L21", "treasury_coupons_11_21y", "Trésor, coupons 11 à 21 ans", "treasury", True),
    Line("PDPOSGSC-G21", "treasury_coupons_gt21y", "Trésor, coupons > 21 ans", "treasury", True),
    Line("PDPOSGS-BFRN", "treasury_frn", "Trésor, taux variable", "treasury", True),
    Line("PDPOSTIPS-L2", "tips_le2y", "TIPS ≤ 2 ans", "treasury", True),
    Line("PDPOSTIPS-G2", "tips_2_6y", "TIPS 2 à 6 ans", "treasury", True),
    Line("PDPOSTIPS-G6L11", "tips_6_11y", "TIPS 6 à 11 ans", "treasury", True),
    Line("PDPOSTIPS-G11", "tips_gt11y", "TIPS > 11 ans", "treasury", True),
    Line("PDPOSFGS-TOT", "agency_ex_mbs_total", "Agences hors MBS, total", "other"),
    Line("PDPOSMBS-TOT", "agency_mbs_total", "MBS d'agence, total", "other"),
    Line("PDPOSCS-TOT", "corporate_total", "Obligations d'entreprise, total", "other"),
    Line("PDPOSSMGO-TOT", "municipal_total", "Municipales, total", "other"),
    Line("PDPOSABS-TOT", "abs_total", "ABS, total", "other"),
)
KEYIDS: tuple[str, ...] = tuple(line.keyid for line in LINES)
COMPONENT_KEYIDS: tuple[str, ...] = tuple(line.keyid for line in LINES if line.component_of_total)


def to_number(v: Any) -> float | None:
    """Valeur servie (chaîne, mesuré) → float ; `None` si ce n'est pas un nombre."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return None
    return None


def break_rows(raw_rows: list[Any]) -> dict[str, float | None]:
    """Lignes brutes `{asofdate, value}` → la rupture retenue seule, triée par date."""
    kept: dict[str, float | None] = {}
    for r in raw_rows:
        if not isinstance(r, dict):
            continue
        d = r.get("asofdate")
        if isinstance(d, str) and d >= BREAK_START:
            kept[d] = to_number(r.get("value"))
    return dict(sorted(kept.items()))


def _percentile(values: list[float], x: float) -> float:
    """Part des semaines de la rupture dont le net est ≤ au net servi (100 = plus haut)."""
    return round(100.0 * sum(v <= x for v in values) / len(values), 1)


def _line_block(line: Line, rows: dict[str, float | None] | None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "key": line.key,
        "label": line.label,
        "group": line.group,
        "nyfed_keyid": line.keyid,
    }
    if rows is None:
        return {**base, "status": "unavailable", "unavailable_reason": "series_unreachable"}
    pts = [(d, v) for d, v in rows.items() if v is not None]
    if not pts:
        return {**base, "status": "unavailable", "unavailable_reason": "no_numeric_value_in_break"}
    d_last, v_last = pts[-1]
    prev_day = (date.fromisoformat(d_last) - timedelta(days=7)).isoformat()
    prev = rows.get(prev_day)
    values = [v for _, v in pts]
    return {
        **base,
        "status": "ok",
        "as_of": d_last,
        "net_musd": v_last,
        # La semaine d'avant exactement ; absente ou non numérique → null.
        "change_1w_musd": (v_last - prev) if prev is not None else None,
        "percentile_in_break": _percentile(values, v_last),
        "weeks_in_break": len(values),
        "non_numeric_in_break": len(rows) - len(values),
    }


def _identity(
    as_of: str | None, series: dict[str, dict[str, float | None] | None]
) -> dict[str, Any]:
    """Total = somme des quinze composantes, sur la semaine servie."""
    out: dict[str, Any] = {
        "rule": "bills + 7 tranches de coupons + taux variable + 4 tranches de TIPS",
        "tolerance_musd": IDENTITY_TOL_MUSD,
        "week": as_of,
    }
    total_rows = series.get(TOTAL_KEYID)
    total = total_rows.get(as_of) if (total_rows and as_of) else None
    parts = [(series.get(k) or {}).get(as_of) if as_of else None for k in COMPONENT_KEYIDS]
    missing = [k for k, v in zip(COMPONENT_KEYIDS, parts) if v is None]
    if total is None or missing:
        return {
            **out,
            "status": "not_checkable",
            "decomposes_total": False,
            "missing_keyids": ([TOTAL_KEYID] if total is None else []) + missing,
            "components_sum_musd": None,
            "gap_musd": None,
        }
    s = sum(parts)  # type: ignore[arg-type]
    gap = total - s
    holds = abs(gap) <= IDENTITY_TOL_MUSD
    return {
        **out,
        "status": "holds" if holds else "broken",
        "decomposes_total": holds,
        "components_sum_musd": s,
        "gap_musd": gap,
    }


def build_payload(
    series: dict[str, dict[str, float | None] | None], today: date
) -> dict[str, Any]:
    """Bloc servi. `series[keyid]` vaut `None` pour une série injoignable."""
    lines = [_line_block(line, series.get(line.keyid)) for line in LINES]
    total_line = lines[0]
    as_of = total_line.get("as_of") or max(
        (b["as_of"] for b in lines if b.get("as_of")), default=None
    )
    total_rows = series.get(TOTAL_KEYID) or {}
    return {
        "as_of": as_of,
        "data_age_days": (today - date.fromisoformat(as_of)).days if as_of else None,
        "units": "millions de dollars, position nette (long − short)",
        "window": {
            "series_break": SERIES_BREAK,
            "from": BREAK_START,
            "to": as_of,
            "weeks": total_line.get("weeks_in_break"),
            "note": (
                "Percentile sur la rupture SBN2024 seule : la NY Fed coupe ses "
                "séries à chaque révision du formulaire, les semaines antérieures "
                "ne sont pas raboutées."
            ),
        },
        "treasury_total": {
            "label": "Trésor, total y compris TIPS",
            "nyfed_label": (
                "U.S. Treasury securities (excluding TIPS) — libellé de la NY Fed, "
                "contredit par la mesure : le total contient les TIPS (R55-0 §5.1)"
            ),
            "identity": _identity(as_of, series),
            "history": [[d, v] for d, v in total_rows.items()],
        },
        "lines": lines,
        "unavailable_keyids": [b["nyfed_keyid"] for b in lines if b["status"] != "ok"],
    }

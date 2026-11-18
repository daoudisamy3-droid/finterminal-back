"""Portefeuille de titres de la Fed (SOMA, NY Fed) — le calcul, sans réseau.

Client : `app/services/nyfed.py`. Mesures : `docs/phase0/soma.md` (R59-0).
Même séparation que `primary_dealers` / `nyfed`.

Ce qui est servi, et pourquoi
-----------------------------
- **Fenêtre depuis le 2014-05-21**, choisie APRÈS la mesure et dite comme
  telle dans le payload (arbitrage `#375`, option A, acceptée par Daoudi le
  2026-11-18). R59-0 : les 815 valeurs vides du résumé (7,43 %, C7 tombé) sont
  toutes antérieures à la première détention du poste (`frn` vide jusqu'au
  2014-05-14, `agencies` vide de 2003-12 à 2008-09) ; depuis le 2014-05-21,
  652 dates, 0 vide. Une valeur vide dans la fenêtre resterait `None`.
- **Le total se décompose en sept postes** (H1 : bills + notes et obligations
  + FRN + TIPS + agences + MBS + CMBS) : 652 dates sur 652 de la fenêtre à
  5·10⁻¹³ près. L'identité se revérifie sur la date servie ; si elle casse,
  `decomposes_total: false` et l'écart est nommé.
- **La compensation d'inflation des TIPS n'entre pas dans le total** (H2 ne
  tient sur aucune date, écart jusqu'à 1,86 %) : servie à part, jamais
  additionnée.
- **Profil d'échéances tiré du détail Trésor ligne à ligne**, servi seulement
  si ce détail se rapproche du résumé le même jour, poste par poste, à 0,01 %
  près (C6 : égal au dollar au 2026-11-10). Sinon il n'est pas servi et la
  raison est nommée. Il ne couvre que le Trésor, en nominal : ni MBS, ni
  agences.
"""

from __future__ import annotations

from datetime import date
from typing import Any

WINDOW_START = "2014-05-21"
# R59-0 C5 : H1 tient à 5·10⁻¹³ ; le critère écrit avant la mesure était 0,001 %.
IDENTITY_TOL_REL = 1e-5
# R59-0 C6 : seuil écrit avant la mesure, le détail est tombé égal au dollar.
DETAIL_TOL_REL = 1e-4
HISTORY_WEEKS = 104

COMPONENTS: tuple[tuple[str, str], ...] = (
    ("bills", "Trésor, bills"),
    ("notesbonds", "Trésor, notes et obligations"),
    ("frn", "Trésor, taux variable (FRN)"),
    ("tips", "Trésor, TIPS (nominal)"),
    ("agencies", "Dette d'agences"),
    ("mbs", "MBS d'agence"),
    ("cmbs", "CMBS d'agence"),
)
TOTAL = "total"
TIPS_COMP = "tipsInflationCompensation"
FIELDS: tuple[str, ...] = (*(k for k, _ in COMPONENTS), TOTAL, TIPS_COMP)

# `securityType` du détail → poste du résumé (R59-0 §2).
DETAIL_TYPES: dict[str, str] = {"Bills": "bills", "NotesBonds": "notesbonds", "FRNs": "frn", "TIPS": "tips"}
# Tranches en années, borne haute incluse ; une échéance le jour même compte
# dans la première (règle de la sonde R59-0).
BUCKETS: tuple[tuple[str, str, float, float | None], ...] = (
    ("le_1y", "≤ 1 an", 0.0, 1.0),
    ("1y_2y", "1 à 2 ans", 1.0, 2.0),
    ("2y_5y", "2 à 5 ans", 2.0, 5.0),
    ("5y_10y", "5 à 10 ans", 5.0, 10.0),
    ("gt_10y", "> 10 ans", 10.0, None),
)


def to_number(v: Any) -> float | None:
    """Valeur servie (chaîne, mesuré) → float ; `None` si vide ou non numérique, jamais 0."""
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


def window_rows(raw_rows: list[Any]) -> dict[str, dict[str, float | None]]:
    """Lignes brutes du résumé → `{date: {poste: valeur}}` depuis `WINDOW_START`, triées."""
    kept: dict[str, dict[str, float | None]] = {}
    for r in raw_rows:
        if not isinstance(r, dict):
            continue
        d = r.get("asOfDate")
        if isinstance(d, str) and d >= WINDOW_START:
            kept[d] = {f: to_number(r.get(f)) for f in FIELDS}
    return dict(sorted(kept.items()))


def detail_rows(raw_holdings: list[Any]) -> list[dict[str, Any]]:
    """Lignes brutes du détail Trésor → les trois champs lus, valeur en nombre ou `None`."""
    out = []
    for h in raw_holdings:
        if not isinstance(h, dict):
            continue
        out.append(
            {
                "maturity_date": h.get("maturityDate"),
                "par": to_number(h.get("parValue")),
                "type": h.get("securityType"),
            }
        )
    return out


def _previous(dates: list[str], d: str) -> str | None:
    """La date publiée juste avant, si elle est à 6-8 jours (R59-0 C3 : 100 % des cas)."""
    i = dates.index(d)
    if i == 0:
        return None
    prev = dates[i - 1]
    gap = (date.fromisoformat(d) - date.fromisoformat(prev)).days
    return prev if 6 <= gap <= 8 else None


def _year_ago(dates: list[str], d: str) -> str | None:
    """La dernière date publiée au plus tard 364 jours avant `d`, à 8 jours près."""
    target = date.fromisoformat(d).toordinal() - 364
    older = [x for x in dates if date.fromisoformat(x).toordinal() <= target]
    if not older or target - date.fromisoformat(older[-1]).toordinal() > 8:
        return None
    return older[-1]


def _diff(v: float | None, ref: float | None) -> float | None:
    """Écart au cent : les montants publiés ont deux décimales, le reste est du bruit de flottant."""
    return round(v - ref, 2) if v is not None and ref is not None else None


def _line(key: str, label: str, rows: dict[str, dict[str, float | None]], d: str, prev: str | None, ya: str | None) -> dict[str, Any]:
    v = rows[d][key]
    out: dict[str, Any] = {
        "key": key,
        "label": label,
        "value_usd": v,
        # La date d'avant ou d'il y a un an absente, ou sa valeur vide → null.
        "change_1w_usd": _diff(v, rows[prev][key] if prev else None),
        "change_1y_usd": _diff(v, rows[ya][key] if ya else None),
    }
    if v is None:
        out["unavailable_reason"] = "non_numeric_value"
    return out


def _identity(values: dict[str, float | None]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "rule": "bills + notes et obligations + FRN + TIPS (nominal) + agences + MBS + CMBS",
        "tolerance_rel": IDENTITY_TOL_REL,
    }
    total = values[TOTAL]
    missing = [k for k, _ in COMPONENTS if values[k] is None]
    if total is None or missing:
        return {
            **out,
            "status": "not_checkable",
            "decomposes_total": False,
            "missing_fields": ([TOTAL] if total is None else []) + missing,
            "components_sum_usd": None,
            "gap_usd": None,
        }
    s = sum(values[k] for k, _ in COMPONENTS)  # type: ignore[misc]
    gap = round(total - s, 2)
    holds = total != 0 and abs(gap / total) <= IDENTITY_TOL_REL
    return {
        **out,
        "status": "holds" if holds else "broken",
        "decomposes_total": holds,
        "components_sum_usd": s,
        "gap_usd": gap,
    }


def _bucket(as_of: date, maturity: date) -> str:
    years = (maturity - as_of).days / 365.25
    for key, _, lo, hi in BUCKETS:
        if years > lo and (hi is None or years <= hi):
            return key
    return BUCKETS[0][0]


def _maturity_profile(
    as_of: str, summary: dict[str, float | None], detail: list[dict[str, Any]] | None, detail_as_of: str | None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "scope": "Trésor seul, en nominal (bills, notes et obligations, FRN, TIPS) : ni MBS, ni agences",
        "as_of": detail_as_of,
        "tolerance_rel": DETAIL_TOL_REL,
    }

    def refused(reason: str, **extra: Any) -> dict[str, Any]:
        return {**out, "status": "unavailable", "unavailable_reason": reason, "buckets": None, **extra}

    if detail is None:
        return refused("detail_unreachable")
    if detail_as_of != as_of:
        return refused("detail_date_mismatch")
    unknown = sorted({str(h["type"]) for h in detail if h["type"] not in DETAIL_TYPES})
    if unknown:
        return refused("unknown_security_type", unknown_types=unknown)
    bad = sum(h["par"] is None or not isinstance(h["maturity_date"], str) for h in detail)
    if bad:
        return refused("non_numeric_detail", non_numeric_rows=bad)
    sums = {t: 0.0 for t in DETAIL_TYPES}
    for h in detail:
        sums[h["type"]] += h["par"]
    reconciliation = {}
    for t, field in DETAIL_TYPES.items():
        ref = summary[field]
        rel = ((sums[t] - ref) / ref) if ref else None
        reconciliation[field] = {"detail_sum_usd": sums[t], "summary_usd": ref, "rel_diff": rel}
    if any(r["rel_diff"] is None or abs(r["rel_diff"]) > DETAIL_TOL_REL for r in reconciliation.values()):
        return refused("detail_does_not_reconcile", reconciliation=reconciliation)
    d0 = date.fromisoformat(as_of)
    par = {k: 0.0 for k, *_ in BUCKETS}
    for h in detail:
        par[_bucket(d0, date.fromisoformat(h["maturity_date"]))] += h["par"]
    total_par = sum(par.values())
    return {
        **out,
        "status": "ok",
        "rows": len(detail),
        "total_par_usd": total_par,
        "reconciliation": reconciliation,
        "buckets": [
            {
                "key": k,
                "label": label,
                "par_usd": par[k],
                "share_pct": round(100.0 * par[k] / total_par, 2) if total_par else None,
            }
            for k, label, *_ in BUCKETS
        ],
    }


def build_payload(
    rows: dict[str, dict[str, float | None]],
    detail: list[dict[str, Any]] | None,
    detail_as_of: str | None,
    today: date,
) -> dict[str, Any] | None:
    """Bloc servi. `None` si la fenêtre ne porte aucune date. `detail` vaut `None` s'il est injoignable."""
    if not rows:
        return None
    dates = list(rows)
    d = dates[-1]
    prev = _previous(dates, d)
    ya = _year_ago(dates, d)
    values = rows[d]
    total = _line(TOTAL, "Total du portefeuille (sept postes)", rows, d, prev, ya)
    return {
        "as_of": d,
        "data_age_days": (today - date.fromisoformat(d)).days,
        "previous_date": prev,
        "year_ago_date": ya,
        "units": "dollars US, montants publiés par la NY Fed",
        "window": {
            "from": WINDOW_START,
            "to": d,
            "weeks": len(dates),
            "chosen_after_measurement": True,
            "note": (
                "Fenêtre choisie après la mesure (R59-0, arbitrage #375) : avant le "
                "2014-05-21, des postes sont vides parce que la Fed ne détenait pas "
                "encore ces titres. Depuis, aucun poste n'est vide."
            ),
        },
        "total": total,
        "components": [_line(k, label, rows, d, prev, ya) for k, label in COMPONENTS],
        "identity": _identity(values),
        "tips_inflation_compensation": {
            **_line(TIPS_COMP, "Compensation d'inflation des TIPS", rows, d, prev, ya),
            "in_total": False,
            "note": "Hors du total publié : la NY Fed ne l'y additionne pas (R59-0, sur aucune date).",
        },
        "history_total": [[x, rows[x][TOTAL]] for x in dates[-HISTORY_WEEKS:]],
        "maturity_profile": _maturity_profile(d, values, detail, detail_as_of),
    }

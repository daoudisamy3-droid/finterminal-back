"""D34 — Phase 0 : une dette inconnue est-elle une dette nulle dans le WACC ?

`wacc()` fait `debt = debt_value or 0.0` : quand `total_debt` rend `null` (une
jambe manque), le poids de la dette devient zéro et le WACC sort `computed`.
Cette sonde compte, sur l'archive SEC passée par le code servi, les émetteurs
dans ce cas, et juge la règle R2 (« zéro seulement sans indice de dette dans la
série ») contre un témoin brut. Protocole et critères, écrits avant la
lecture : `docs/phase0/wacc-dette-inconnue.md`.

    python -m scripts.measure_wacc_dette_inconnue --archive mesures/companyfacts.zip

Hors réseau : l'archive seule.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import dcf  # noqa: E402
from app.services import quality_scores as qs  # noqa: E402
from app.services.financial_metrics import period_end_of  # noqa: E402
from app.services.xbrl_facts import extract_fundamentals  # noqa: E402

OUT_JSON = Path("docs/phase0/wacc-dette-inconnue.json")
MIN_YEAR = 2024
C2_MAX_SHARE = 0.05
NAMED_CIK = 1756262  # TMDX, lu dans l'archive

CURRENT_CONCEPTS = ("debt_current", "long_term_debt_current", "short_term_borrowings")

WITNESS = {
    "us-gaap": (
        "LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtCurrent", "DebtCurrent",
        "ShortTermBorrowings", "ConvertibleDebtNoncurrent", "ConvertibleDebtCurrent",
        "ConvertibleNotesPayable", "ConvertibleNotesPayableCurrent",
        "OtherLongTermDebtNoncurrent", "OtherLongTermDebt", "OtherLongTermDebtCurrent",
        "LongTermNotesPayable", "NotesPayable", "NotesPayableCurrent", "LineOfCredit",
        "LinesOfCreditCurrent", "LongTermLineOfCredit", "SeniorNotes", "SecuredDebt",
        "UnsecuredDebt", "SubordinatedDebt", "LoansPayable", "LongTermLoansPayable",
        "NotesAndLoansPayable", "CommercialPaper", "DebtInstrumentCarryingAmount",
        "LongTermDebtFairValue", "DebtLongtermAndShorttermCombinedAmount",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
    ),
    "ifrs-full": (
        "Borrowings", "LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings",
        "ShorttermBorrowings", "CurrentPortionOfLongtermBorrowings",
        "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "BondsIssued",
        "NotesAndDebenturesIssued",
    ),
}


def _pos(x: Any) -> bool:
    return x is not None and float(x) > 0


def witnesses(raw: dict[str, Any], end: str | None, currency: str | None) -> list[str]:
    """Tags témoins portant un instantané > 0 à la clôture, dans la devise servie."""
    if not end or not currency:
        return []
    found = []
    facts = raw.get("facts") or {}
    for taxonomy, tags in WITNESS.items():
        block = facts.get(taxonomy) or {}
        for tag in tags:
            rows = ((block.get(tag) or {}).get("units") or {}).get(currency) or []
            if any("start" not in r and r.get("end") == end and _pos(r.get("val")) for r in rows):
                found.append(f"{taxonomy}:{tag}")
    return found


def classify(raw: dict[str, Any]) -> dict[str, Any] | None:
    fundamentals = extract_fundamentals(raw)
    series = qs._Series(fundamentals)
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    years = sorted(series.values.get("net_income", {}), reverse=True)
    if not classified or not years or years[0] < MIN_YEAR:
        return None
    year = years[0]
    debt, detail = dcf.total_debt(series, year)
    line: dict[str, Any] = {
        "cik": int(raw.get("cik") or 0), "entity": raw.get("entityName"),
        "taxonomy": fundamentals.get("taxonomy"), "currency": fundamentals.get("currency"),
        "year": year, "debt_known": debt is not None,
    }
    if debt is not None:
        return line
    ltd = series.value("long_term_debt", year)
    currents = {c: series.value(c, year) for c in CURRENT_CONCEPTS}
    interest = series.value("interest_expense", year)
    hints = []
    if _pos(ltd):
        hints.append("long_term_debt")
    hints += [c for c, v in currents.items() if _pos(v)]
    if _pos(interest):
        hints.append("interest_expense")
    end = period_end_of(series.concepts, year)
    line.update(
        period_end=end,
        legs={"long_term_debt": ltd is not None,
              "current": any(v is not None for v in currents.values())},
        leg_positive=_pos(ltd) or any(_pos(v) for v in currents.values()),
        current_debt_reason=detail.get("current_debt_reason"),
        r2_hints=hints,
        witnesses=witnesses(raw, end, fundamentals.get("currency")),
        values={"long_term_debt": dcf._f(ltd), **{c: dcf._f(v) for c, v in currents.items()},
                "interest_expense": dcf._f(interest)},
    )
    return line


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    counts = Counter()
    known = 0
    n0: list[dict[str, Any]] = []
    with zipfile.ZipFile(args.archive) as zf:
        for name in zf.namelist():
            if not name.startswith("CIK") or not name.endswith(".json"):
                continue
            counts["files"] += 1
            try:
                raw = json.loads(zf.read(name))
            except Exception:  # noqa: BLE001 - compté
                counts["unreadable"] += 1
                continue
            try:
                line = classify(raw)
            except Exception as exc:  # noqa: BLE001 - compté et nommé
                counts["error:" + type(exc).__name__] += 1
                continue
            if line is None:
                counts["outside_population"] += 1
                continue
            if line["debt_known"]:
                known += 1
            else:
                n0.append(line)

    n = known + len(n0)
    z2 = [r for r in n0 if not r["r2_hints"]]
    z2_wit = [r for r in z2 if r["witnesses"]]
    n0_wit = [r for r in n0 if r["witnesses"]]
    named = [r for r in n0 if r["cik"] == NAMED_CIK]
    c1 = bool(named) and bool(named[0]["r2_hints"])
    c2 = bool(z2) and len(z2_wit) / len(z2) <= C2_MAX_SHARE

    def legs(r: dict[str, Any]) -> str:
        lt, cur = r["legs"]["long_term_debt"], r["legs"]["current"]
        return "both_tags_but_null" if lt and cur else (
            "long_term_only" if lt else "current_only" if cur else "none")

    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": dict(counts),
        "N": n,
        "debt_known": known,
        "N0": len(n0),
        "N0_share": len(n0) / n if n else None,
        "N0_by_legs": dict(Counter(legs(r) for r in n0)),
        "N0_by_current_reason": dict(Counter(str(r["current_debt_reason"]) for r in n0)),
        "N0_leg_positive": sum(1 for r in n0 if r["leg_positive"]),
        "N0_with_r2_hint": len(n0) - len(z2),
        "N0_hint_counts": dict(Counter(h for r in n0 for h in r["r2_hints"])),
        "N0_with_witness": len(n0_wit),
        "N0_with_witness_share": len(n0_wit) / len(n0) if n0 else None,
        "N0_by_taxonomy": dict(Counter(str(r["taxonomy"]) for r in n0)),
        "C1": {"named_in_N0": bool(named), "named_line": named[0] if named else None,
               "passes": c1},
        "C2": {"Z2": len(z2), "Z2_with_witness": len(z2_wit),
               "share": len(z2_wit) / len(z2) if z2 else None,
               "threshold": C2_MAX_SHARE, "passes": c2},
        "decision": "R2" if c1 and c2 else "R1",
        "Z2_witness_tags": dict(Counter(t for r in z2_wit for t in r["witnesses"]).most_common()),
        "Z2_with_witness_lines": z2_wit,
        "N0_hint_without_witness": sum(1 for r in n0 if r["r2_hints"] and not r["witnesses"]),
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

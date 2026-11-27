"""D37 — Phase 0 : ce qui prouve la dette courante quand les trois balises manquent.

`resolve_current_debt` (`app/services/quality_scores.py`) rend `null`
(`current_debt_not_reported`) quand ni `DebtCurrent`, ni `LongTermDebtCurrent`,
ni `ShortTermBorrowings` ne sont publiées : le ROIC sort vide. Cette sonde juge
trois règles de substitution, chacune sur un contrôle qui publie la vraie
valeur, puis sur la cible elle-même contre le `Current Debt` de Yahoo (témoin,
jamais source). Protocole et critères, écrits avant la lecture :
`docs/phase0/dette-courante-preuves.md`.

    python -m scripts.measure_dette_courante_preuves --archive mesures/companyfacts.zip

Réseau : Yahoo pour les seuls panels cibles. Aucune réponse Yahoo sur tous les
panels : sortie 3, rien d'écrit.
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

from app.services import quality_scores as qs  # noqa: E402
from app.services.financial_metrics import period_end_of  # noqa: E402
from app.services.xbrl_facts import extract_fundamentals  # noqa: E402

OUT_JSON = Path("docs/phase0/dette-courante-preuves.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
MIN_YEAR = 2024
ANNUAL_FORMS = ("10-K", "10-K/A")
# Lus avant le protocole (KEX, MPWR, NAVN, ARDX) : hors panels, relevés à part.
NAMED = {56047: "KEX", 1280452: "MPWR", 1639723: "NAVN", 1437402: "ARDX"}

# Liste A, figée avant la lecture : balises de dette dont le nom dit
# « courant » ou « court terme », hors les trois de la chaîne et hors locations.
CURRENT_DEBT_TAGS = (
    "NotesPayableCurrent", "LoansPayableCurrent", "LinesOfCreditCurrent",
    "NotesPayableToBankCurrent", "ConvertibleNotesPayableCurrent",
    "ConvertibleDebtCurrent", "ConvertibleSubordinatedDebtCurrent",
    "SecuredDebtCurrent", "UnsecuredDebtCurrent", "SubordinatedDebtCurrent",
    "SeniorNotesCurrent", "OtherLongTermDebtCurrent", "LongTermNotesPayableCurrent",
    "NotesAndLoansPayableCurrent", "ShortTermBankLoansAndNotesPayable",
    "ShortTermNonBankLoansAndNotesPayable", "CommercialPaper",
    "OtherShortTermBorrowings", "BankOverdrafts",
    "NotesPayableRelatedPartiesClassifiedCurrent",
)
TOTAL_LTD = "LongTermDebt"
NONCURRENT_LTD = "LongTermDebtNoncurrent"
NEXT_12M = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"

RULES = ("R1", "R1s", "R2", "R3")
KC_MIN = 30
KC_SHARE = 0.95
KC_TOL = 0.01
KT_PANEL_MAX = 40
KT_MIN = 15
KT_SHARE = 0.90
KT_TOL = 0.02
ABS_TOL = 1000.0
RETRIES = 2


def fact(raw: dict[str, Any], tag: str, end: str, currency: str) -> float | None:
    """Un fait instantané à la clôture : dépôt annuel, `filed` le plus récent."""
    rows = ((((raw.get("facts") or {}).get("us-gaap") or {}).get(tag) or {})
            .get("units") or {}).get(currency) or []
    best = None
    for r in rows:
        if "start" in r or r.get("end") != end or r.get("form") not in ANNUAL_FORMS:
            continue
        if r.get("val") is None or not r.get("filed"):
            continue
        if best is None or r["filed"] > best["filed"]:
            best = r
    return float(best["val"]) if best is not None else None


def rules(raw: dict[str, Any], end: str, currency: str) -> dict[str, Any]:
    """Ce que chaque règle rendrait, `None` si elle ne se déclenche pas."""
    a = {t: v for t in CURRENT_DEBT_TAGS if (v := fact(raw, t, end, currency)) is not None}
    total, noncurrent = fact(raw, TOTAL_LTD, end, currency), fact(raw, NONCURRENT_LTD, end, currency)
    r2 = None
    if total is not None and noncurrent is not None and total >= noncurrent:
        r2 = total - noncurrent
    return {
        "A": a,
        "R1": next(iter(a.values())) if len(a) == 1 else None,
        "R1s": sum(a.values()) if len(a) >= 2 else None,
        "R2": r2,
        "R2_negative": total is not None and noncurrent is not None and total < noncurrent,
        "R3": fact(raw, NEXT_12M, end, currency),
    }


def within(value: float, truth: float, tol: float) -> bool:
    return abs(value - truth) <= max(tol * abs(truth), ABS_TOL)


def classify(raw: dict[str, Any]) -> dict[str, Any] | None:
    fundamentals = extract_fundamentals(raw)
    if fundamentals.get("taxonomy") != "us-gaap":
        return None
    series = qs._Series(fundamentals)
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    years = sorted(series.values.get("net_income", {}), reverse=True)
    if not classified or not years or years[0] < MIN_YEAR:
        return None
    year = years[0]
    end = period_end_of(series.concepts, year)
    currency = fundamentals.get("currency")
    if not end or not currency:
        return {"group": "no_end"}
    _value, basis, reason = qs.resolve_current_debt(series, year)
    dc = series.value("debt_current", year)
    ltc = series.value("long_term_debt_current", year)
    stb = series.value("short_term_borrowings", year)
    ltc_tag = (series.point("long_term_debt_current", year) or {}).get("tag_used")
    line: dict[str, Any] = {
        "cik": int(raw.get("cik") or 0), "entity": raw.get("entityName"), "year": year,
        "end": end, "currency": currency, "basis": basis, "reason": reason,
        "debt_current": float(dc) if dc is not None else None,
        "long_term_debt_current": float(ltc) if ltc is not None else None,
        "long_term_debt_current_tag": ltc_tag,
        "short_term_borrowings": float(stb) if stb is not None else None,
    }
    line.update(rules(raw, end, currency))
    line["target"] = reason == "current_debt_not_reported"
    # Contrôle de R1 / R1s : le total publié, sans aucune des deux composantes
    # de la chaîne — l'émetteur ressemble à la cible, la vérité est connue.
    line["control_R1"] = dc is not None and ltc is None and stb is None
    # Contrôle de R2 / R3 : la part courante du long terme publiée sous son
    # tag strict (sans les locations).
    line["control_R23"] = ltc is not None and ltc_tag == "LongTermDebtCurrent"
    return line


def ticker_map() -> dict[int, str]:
    data = json.loads(TICKERS.read_text(encoding="utf-8"))
    fields = data["fields"]
    i_cik, i_tic = fields.index("cik"), fields.index("ticker")
    out: dict[int, str] = {}
    for row in data["data"]:
        out.setdefault(int(row[i_cik]), str(row[i_tic]))
    return out


_YAHOO: dict[str, Any] = {}


def yahoo_current_debt(symbol: str, end: str) -> tuple[float | None, str]:
    import yfinance as yf

    if symbol not in _YAHOO:
        bs = None
        for attempt in range(RETRIES + 1):
            try:
                bs = yf.Ticker(symbol).balance_sheet
                break
            except Exception:  # noqa: BLE001 - relu, puis nommé
                time.sleep(2.0 * (attempt + 1))
        _YAHOO[symbol] = bs
    bs = _YAHOO[symbol]
    if bs is None:
        return None, "yahoo_error"
    if bs.empty:
        return None, "yahoo_empty"
    if "Current Debt" not in bs.index:
        return None, "no_current_debt_row"
    for col in bs.columns:
        if str(col)[:10] == end:
            v = bs.loc["Current Debt", col]
            if v is None or v != v:  # NaN
                return None, "nan_at_end"
            return float(v), "ok"
    return None, "no_column_at_end"


def control(lines: list[dict[str, Any]], rule: str) -> dict[str, Any]:
    key = "control_R1" if rule in ("R1", "R1s") else "control_R23"
    truth_key = "debt_current" if rule in ("R1", "R1s") else "long_term_debt_current"
    rows = [r for r in lines if r[key] and r[rule] is not None]
    ok = [r for r in rows if within(r[rule], r[truth_key], KC_TOL)]
    misses = [{"cik": r["cik"], "entity": r["entity"], "end": r["end"], "rule": r[rule],
               "truth": r[truth_key], "A": r["A"]} for r in rows if r not in ok]
    share = len(ok) / len(rows) if rows else None
    decidable = len(rows) >= KC_MIN
    return {"judged": len(rows), "within": len(ok), "share": share, "decidable": decidable,
            "passes": decidable and share >= KC_SHARE,
            "zero_truth": sum(1 for r in rows if r[truth_key] == 0),
            "misses": sorted(misses, key=lambda m: -abs(m["rule"] - m["truth"]))[:40]}


def target_panel(t: list[dict[str, Any]], rule: str, tickers: dict[int, str]) -> dict[str, Any]:
    mapped = sorted((r for r in t if r[rule] is not None and r["cik"] in tickers
                     and r["cik"] not in NAMED), key=lambda r: (-r[rule], r["cik"]))
    step = max(1, len(mapped) // KT_PANEL_MAX)
    panel = mapped[::step][:KT_PANEL_MAX]
    judged, unwitnessed = [], []
    for r in panel:
        symbol = tickers[r["cik"]]
        y, why = yahoo_current_debt(symbol, r["end"])
        row = {"symbol": symbol, "cik": r["cik"], "entity": r["entity"], "end": r["end"],
               "rule": r[rule], "A": r["A"], "yahoo": y, "why": why}
        if y is None:
            unwitnessed.append(row)
            continue
        row["within"] = within(r[rule], y, KT_TOL)
        judged.append(row)
    ok = sum(1 for j in judged if j["within"])
    share = ok / len(judged) if judged else None
    decidable = len(judged) >= KT_MIN
    return {"mapped": len(mapped), "step": step, "panel": len(panel), "judged": len(judged),
            "within": ok, "share": share, "decidable": decidable,
            "passes": decidable and share >= KT_SHARE,
            "unwitnessed": len(unwitnessed),
            "unwitnessed_by_reason": dict(Counter(u["why"] for u in unwitnessed)),
            "judged_lines": judged, "unwitnessed_lines": unwitnessed}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    counts: Counter = Counter()
    lines: list[dict[str, Any]] = []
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
            if line.get("group") == "no_end":
                counts["no_end"] += 1
                continue
            counts["population"] += 1
            counts["reason:" + str(line["reason"])] += 1
            lines.append(line)

    t = [r for r in lines if r["target"]]
    tickers = ticker_map()
    result: dict[str, Any] = {}
    for rule in RULES:
        result[rule] = {"fires_on_T": sum(1 for r in t if r[rule] is not None),
                        "zero_on_T": sum(1 for r in t if r[rule] == 0),
                        "Kc": control(lines, rule),
                        "Kt": target_panel(t, rule, tickers)}
    all_unwitnessed = [u for rule in RULES for u in result[rule]["Kt"]["unwitnessed_lines"]]
    any_judged = any(result[rule]["Kt"]["judged"] for rule in RULES)
    if all_unwitnessed and not any_judged and all(u["why"] == "yahoo_error" for u in all_unwitnessed):
        sys.stdout.write("reseau: Yahoo muet sur tous les panels -- sortie 3, rien d'ecrit\n")
        return 3
    for rule in RULES:
        kc, kt = result[rule]["Kc"], result[rule]["Kt"]
        result[rule]["decision"] = ("retained" if kc["passes"] and kt["passes"] else
                                    "undecidable" if not (kc["decidable"] and kt["decidable"]) else
                                    "refused")

    firing = [r for r in t if any(r[k] is not None for k in RULES)]
    disagree = [r for r in firing
                if len({round(r[k]) for k in RULES if r[k] is not None}) > 1]
    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": dict(counts),
        "T": len(t),
        "T_any_rule": len(firing),
        "T_rules_disagree": len(disagree),
        "T_by_A_tag": dict(Counter(k for r in t for k in r["A"]).most_common()),
        "A_tags_never_seen": [k for k in CURRENT_DEBT_TAGS
                              if not any(k in r["A"] for r in lines)],
        "T_R2_negative": sum(1 for r in t if r["R2_negative"]),
        "named": {NAMED[r["cik"]]: {k: r[k] for k in ("end", "reason", "A", *RULES)}
                  for r in lines if r["cik"] in NAMED},
        "rules": result,
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    decisions = ", ".join(f"{k} {result[k]['decision']}" for k in RULES)
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s : {decisions}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

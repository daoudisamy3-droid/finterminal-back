"""D35 — Phase 0 : la dette long terme publiée seulement par ses composantes.

La chaîne `long_term_debt` d'`xbrl_facts` ne connaît que des totaux. `TMDX`
porte sa dette long terme depuis 2023 en deux composantes
(`ConvertibleDebtNoncurrent`, `OtherLongTermDebtNoncurrent`), d'où une série
vide. Cette sonde juge la règle « somme des composantes, faute de total » :
sur un contrôle qui publie le total (compte-t-elle deux fois ?) et sur la cible
elle-même contre le `Long Term Debt` de Yahoo (témoin, jamais source).
Protocole et critères, écrits avant la lecture :
`docs/phase0/dette-long-terme-composantes.md`.

    python -m scripts.measure_dette_long_terme_composantes --archive mesures/companyfacts.zip

Réseau : Yahoo pour le seul panel de K2. Aucune réponse Yahoo : sortie 3,
rien d'écrit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import dcf  # noqa: E402
from app.services import quality_scores as qs  # noqa: E402
from app.services.financial_metrics import period_end_of  # noqa: E402
from app.services.xbrl_facts import extract_fundamentals  # noqa: E402

OUT_JSON = Path("docs/phase0/dette-long-terme-composantes.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
MIN_YEAR = 2024
NAMED_CIK = 1756262  # TMDX, lu avant le protocole : hors panel
ANNUAL_FORMS = ("10-K", "10-K/A")

COMPONENTS = (
    "ConvertibleDebtNoncurrent", "OtherLongTermDebtNoncurrent",
    "ConvertibleSubordinatedDebtNoncurrent", "LongTermNotesPayable",
    "LongTermLoansPayable", "LongTermLineOfCredit", "SeniorLongTermNotes",
    "SecuredLongTermDebt", "UnsecuredLongTermDebt", "SubordinatedLongTermDebt",
)

K1_MAX_SHARE = 0.02
K1_TOLERANCE = 0.01
K2_PANEL_MAX = 40
K2_MIN_JUDGED = 15
K2_TOLERANCE = 0.02
K2_MIN_SHARE = 0.90
C_CLOSE = 0.01
RETRIES = 2


def components(raw: dict[str, Any], end: str, currency: str) -> dict[str, float]:
    """Chaque composante de L à la clôture : dépôt annuel, `filed` le plus récent."""
    block = (raw.get("facts") or {}).get("us-gaap") or {}
    out: dict[str, float] = {}
    for tag in COMPONENTS:
        rows = ((block.get(tag) or {}).get("units") or {}).get(currency) or []
        best = None
        for r in rows:
            if "start" in r or r.get("end") != end or r.get("form") not in ANNUAL_FORMS:
                continue
            if r.get("val") is None or not r.get("filed"):
                continue
            if best is None or r["filed"] > best["filed"]:
                best = r
        if best is not None:
            out[tag] = float(best["val"])
    return out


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
    parts = components(raw, end, currency)
    s = sum(parts.values())
    ltd = series.value("long_term_debt", year)
    point = series.point("long_term_debt", year) or {}
    line: dict[str, Any] = {
        "cik": int(raw.get("cik") or 0), "entity": raw.get("entityName"), "year": year,
        "end": end, "currency": currency, "components": parts, "S": s,
        "long_term_debt": dcf._f(ltd), "tag_used": point.get("tag_used"),
    }
    if ltd is None:
        line["group"] = "T" if s > 0 else "no_ltd_no_component"
        if s > 0:
            before, _ = dcf.total_debt(series, year)
            series.values.setdefault("long_term_debt", {})[year] = Decimal(str(s))
            after, detail = dcf.total_debt(series, year)
            line["total_debt_before"] = before
            line["total_debt_after_R"] = after
            line["current_debt_reason_after_R"] = detail.get("current_debt_reason")
        return line
    if point.get("tag_used") == "LongTermDebtNoncurrent" and s > 0:
        line["group"] = "C"
    else:
        line["group"] = "other_known"
    return line


def ticker_map() -> dict[int, str]:
    data = json.loads(TICKERS.read_text(encoding="utf-8"))
    fields = data["fields"]
    i_cik, i_tic = fields.index("cik"), fields.index("ticker")
    out: dict[int, str] = {}
    for row in data["data"]:
        out.setdefault(int(row[i_cik]), str(row[i_tic]))
    return out


def yahoo_long_term_debt(symbol: str, end: str) -> tuple[float | None, str]:
    import yfinance as yf

    bs = None
    for attempt in range(RETRIES + 1):
        try:
            bs = yf.Ticker(symbol).balance_sheet
            break
        except Exception:  # noqa: BLE001 - relu, puis nommé
            time.sleep(2.0 * (attempt + 1))
    if bs is None:
        return None, "yahoo_error"
    if bs.empty:
        return None, "yahoo_empty"
    if "Long Term Debt" not in bs.index:
        return None, "no_long_term_debt_row"
    for col in bs.columns:
        if str(col)[:10] == end:
            v = bs.loc["Long Term Debt", col]
            if v is None or v != v:  # NaN
                return None, "nan_at_end"
            return float(v), "ok"
    return None, "no_column_at_end"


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
            counts["group:" + line["group"]] += 1
            if line["group"] in ("T", "C"):
                lines.append(line)

    t = [r for r in lines if r["group"] == "T"]
    c = [r for r in lines if r["group"] == "C"]

    # K1 — sur C
    over = [r for r in c if r["S"] > (1 + K1_TOLERANCE) * r["long_term_debt"]]
    close = [r for r in c if r["long_term_debt"] and abs(r["S"] - r["long_term_debt"]) <= C_CLOSE * r["long_term_debt"]]
    k1_share = len(over) / len(c) if c else None
    k1 = bool(c) and k1_share <= K1_MAX_SHARE

    # K2 — panel de T contre Yahoo
    tickers = ticker_map()
    mapped = sorted(
        (r for r in t if r["cik"] in tickers and r["cik"] != NAMED_CIK),
        key=lambda r: -r["S"],
    )
    step = max(1, len(mapped) // K2_PANEL_MAX)
    panel = mapped[::step][:K2_PANEL_MAX]
    judged, unwitnessed = [], []
    for r in panel:
        symbol = tickers[r["cik"]]
        y, why = yahoo_long_term_debt(symbol, r["end"])
        row = {"symbol": symbol, "cik": r["cik"], "entity": r["entity"], "end": r["end"],
               "S": r["S"], "components": r["components"], "yahoo": y, "why": why}
        if y is None or y <= 0:
            unwitnessed.append(row)
            continue
        row["gap"] = (r["S"] - y) / y
        row["within"] = abs(row["gap"]) <= K2_TOLERANCE
        judged.append(row)
    if panel and all(u["why"] == "yahoo_error" for u in unwitnessed) and not judged:
        sys.stdout.write("reseau: Yahoo muet sur tout le panel -- sortie 3, rien d'ecrit\n")
        return 3
    within = sum(1 for j in judged if j["within"])
    k2_decidable = len(judged) >= K2_MIN_JUDGED
    k2_share = within / len(judged) if judged else None
    k2 = k2_decidable and k2_share >= K2_MIN_SHARE

    named = [r for r in t if r["cik"] == NAMED_CIK]
    rescued = [r for r in t if r.get("total_debt_before") is None and r.get("total_debt_after_R") is not None]

    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": dict(counts),
        "T": len(t),
        "T_by_combination": dict(Counter("+".join(sorted(r["components"])) for r in t).most_common(25)),
        "T_by_component": dict(Counter(k for r in t for k in r["components"]).most_common()),
        "T_rescued_from_D34_N0": len(rescued),
        "T_still_null_reason": dict(Counter(str(r.get("current_debt_reason_after_R")) for r in t
                                            if r.get("total_debt_after_R") is None)),
        "named_TMDX": named[0] if named else None,
        "C": len(c),
        "C_close_1pct": len(close),
        "C_close_share": len(close) / len(c) if c else None,
        "K1": {"over": len(over), "share": k1_share, "threshold": K1_MAX_SHARE, "passes": k1,
               "over_by_component": dict(Counter(k for r in over for k in r["components"]).most_common()),
               "over_lines": sorted(over, key=lambda r: -(r["S"] / max(r["long_term_debt"], 1.0)))[:40]},
        "K2": {"mapped": len(mapped), "step": step, "panel": len(panel), "judged": len(judged),
               "unwitnessed": len(unwitnessed),
               "unwitnessed_by_reason": dict(Counter(u["why"] for u in unwitnessed)),
               "within": within, "share": k2_share, "threshold": K2_MIN_SHARE,
               "decidable": k2_decidable, "passes": k2,
               "judged_lines": judged, "unwitnessed_lines": unwitnessed},
        "decision": "R" if k1 and k2 else ("undecidable" if not k2_decidable else "blocked"),
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s, decision {out['decision']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

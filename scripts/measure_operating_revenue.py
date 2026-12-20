"""D236-2 : `Operating Revenue` de Yahoo contre le chiffre d'affaires déposé à la SEC.

    python -m scripts.measure_operating_revenue --fetch   # gèle Yahoo + archive SEC (poste)
    python -m scripts.measure_operating_revenue           # relit le gel

Protocole et critères, commités avant lecture :
`docs/phase0/chiffre-affaires-operating-revenue.md`.
"""

from __future__ import annotations

import json
import math
import re
import sys
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402

OUT = Path("docs/phase0/chiffre-affaires-operating-revenue.json")
ARCHIVE = "mesures/companyfacts.zip"
TICKERS = Path("mesures/company_tickers_exchange.json")
PANEL_SIZE = 60
ALREADY_READ = {
    "EOG", "XOM", "MSFT", "JPM", "BKTI", "RIO", "TMDX", "TTAN", "NAVN", "RS", "MPWR",
    "KEX", "ARDX", "BGL", "OXY", "AXGN", "ACIW", "RGLD", "ADI", "MATX", "COLL",
}
PLAIN = re.compile(r"^[A-Z]{1,5}$")
TOLERANCE = 0.01
END_DAYS = 7
C1, C2, C2_MIN_CELLS, C3 = 0.95, 0.90, 4, 0.80
FINANCIAL = "Financial Services"


def panel() -> list[tuple[str, int]]:
    rows = json.loads(TICKERS.read_text(encoding="utf-8"))["data"]
    seen: set[int] = set()
    out = []
    for cik, _name, ticker, _exchange in rows:
        if cik in seen or not ticker or not PLAIN.match(ticker):
            continue
        seen.add(cik)
        if ticker in ALREADY_READ:
            continue
        out.append((ticker, cik))
        if len(out) == PANEL_SIZE:
            break
    return out


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def yahoo(symbol: str) -> dict[str, Any]:
    import yfinance

    ticker = yfinance.Ticker(symbol)
    frame = ticker.income_stmt
    lines: dict[str, dict[str, float | None]] = {}
    if frame is not None and not frame.empty:
        for label in ("Operating Revenue", "Total Revenue"):
            if label in frame.index:
                lines[label] = {str(c)[:10]: _number(frame.at[label, c]) for c in frame.columns}
    info = ticker.info or {}
    return {"currency": info.get("financialCurrency"), "sector": info.get("sector"), "lines": lines}


def sec(zf: zipfile.ZipFile, cik: int) -> dict[str, Any]:
    try:
        facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
    except KeyError:
        return {"currency": None, "revenues": [], "absent": True}
    body = xf.extract_fundamentals(facts)
    series = body["concepts"]["revenues"]["series"]
    return {
        "currency": body["currency"],
        "revenues": [{"end": str(r["end"])[:10], "value": r["value"], "tag": r.get("tag_used")} for r in series],
    }


def fetch() -> int:
    rows = {}
    with zipfile.ZipFile(ARCHIVE) as zf:
        for symbol, cik in panel():
            try:
                y = yahoo(symbol)
            except Exception as error:  # nommée dans le gel, jamais avalée
                y = {"error": type(error).__name__}
            rows[symbol] = {"cik": cik, "yahoo": y, "sec": sec(zf, cik)}
            sys.stdout.write(f"{symbol} ")
            sys.stdout.flush()
    control = rows.get("AAPL", {}).get("yahoo", {})
    if not control.get("lines"):
        print("\ncontrole AAPL muet : rien d'ecrit")
        return 3
    OUT.write_text(
        json.dumps({"fetched": date.today().isoformat(), "rows": rows}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("\ngel ecrit")
    return 0


def _days(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def cells(symbol: str, row: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    y, s = row["yahoo"], row["sec"]
    if "error" in y:
        return [], ["lecture_yahoo_en_erreur"]
    op = y["lines"].get("Operating Revenue") or {}
    op = {end: v for end, v in op.items() if v is not None}
    if not op:
        return [], ["yahoo_sans_operating_revenue"]
    if not s["revenues"]:
        return [], ["sec_sans_chiffre"]
    if y["currency"] and s["currency"] and y["currency"] != s["currency"]:
        return [], ["devises_differentes"]
    out, skipped = [], []
    for end, value in sorted(op.items(), reverse=True):
        match = [r for r in s["revenues"] if _days(r["end"], end) <= END_DAYS]
        if not match:
            skipped.append("cloture_sans_vis_a_vis")
            continue
        ref = match[0]["value"]
        gap = value / ref - 1 if ref else None
        out.append({
            "symbol": symbol, "end": end, "yahoo": value, "sec": ref, "tag": match[0]["tag"],
            "gap": gap, "ok": gap is not None and abs(gap) <= TOLERANCE,
            "financial": y.get("sector") == FINANCIAL,
        })
    return out, skipped


def judge() -> int:
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    rows = frozen["rows"]
    all_cells: list[dict[str, Any]] = []
    skipped: dict[str, int] = {}
    served = 0
    print(f"gel du {frozen['fetched']}, {len(rows)} titres, tolerance {TOLERANCE:.0%}")
    for symbol, row in rows.items():
        found, why = cells(symbol, row)
        if (row["yahoo"].get("lines") or {}).get("Operating Revenue"):
            if any(v is not None for v in row["yahoo"]["lines"]["Operating Revenue"].values()):
                served += 1
        for reason in why:
            skipped[reason] = skipped.get(reason, 0) + 1
        all_cells += found
        total = row["yahoo"].get("lines", {}).get("Total Revenue") if "error" not in row["yahoo"] else None
        total_served = sum(1 for v in (total or {}).values() if v is not None)
        bad = [c for c in found if not c["ok"]]
        print(f"{symbol:6} secteur={row['yahoo'].get('sector')!s:22} cellules={len(found)} ecarts={len(bad)} "
              f"total_revenue_servi={total_served} {','.join(why)}")
        for c in bad:
            gap = "-" if c["gap"] is None else f"{c['gap']:+.2%}"
            print(f"       ECART {c['end']} yahoo={c['yahoo']:.0f} sec={c['sec']:.0f} ({c['tag']}) {gap}")
    ok = sum(c["ok"] for c in all_cells)
    fin = [c for c in all_cells if c["financial"]]
    fin_ok = sum(c["ok"] for c in fin)
    share = ok / len(all_cells) if all_cells else 0.0
    print(f"C1 : {ok}/{len(all_cells)} = {share:.2%} (seuil {C1:.0%}) -> {'passe' if share >= C1 else 'echoue'}")
    if len(fin) >= C2_MIN_CELLS:
        fs = fin_ok / len(fin)
        print(f"C2 : {fin_ok}/{len(fin)} = {fs:.2%} (seuil {C2:.0%}) -> {'passe' if fs >= C2 else 'echoue'}")
    else:
        print(f"C2 : {len(fin)} cellules financieres, moins de {C2_MIN_CELLS} : non juge")
    cs = served / len(rows) if rows else 0.0
    print(f"C3 : {served}/{len(rows)} = {cs:.2%} (seuil {C3:.0%}) -> {'passe' if cs >= C3 else 'echoue'}")
    print(f"non juges : {skipped}")
    return 0


def november() -> None:
    """Avant la panne : les deux lignes dans le gel de D71-0 (2026-11-28)."""
    frozen = json.loads(Path("docs/phase0/year-ago-revenue.json").read_text(encoding="utf-8"))
    same = diff = 0
    for symbol, row in frozen["rows"].items():
        for col in (row.get("annual") or []) + (row.get("quarters") or []):
            total, op = col.get("Total Revenue"), col.get("Operating Revenue")
            if total is None or op is None or not total:
                continue
            if abs(op / total - 1) <= TOLERANCE:
                same += 1
            else:
                diff += 1
                print(f"  novembre {symbol} {col['end']} total={total:.0f} operating={op:.0f} {op / total - 1:+.2%}")
    print(f"gel du {frozen['fetched']} : egales a 1 % {same}, differentes {diff}")


def quality_without_revenue() -> None:
    """Ce que perd `ticker_quality` sur AIXTRON (fixture réelle), sans `Total Revenue`."""
    from app.services import quality_scores, yf_fundamentals

    d = json.loads(Path("tests/fixtures/yf_fundamentals/AIXA.DE.json").read_text(encoding="utf-8"))
    for label, income in (("avec", d["income"]),
                          ("sans", {k: v for k, v in d["income"].items() if k != "Total Revenue"})):
        f = yf_fundamentals.build_fundamentals_long(income, d["balance"], d["cashflow"], d["info"])
        y = quality_scores.compute_quality(f, years=1)["years"][0]
        print(f"AIXA.DE {label} Total Revenue : dupont {y['dupont']['three_factor']['status']}, "
              f"piotroski {y['piotroski']['score']} sur {y['piotroski']['criteria_evaluated']} criteres, "
              f"beneish {y['beneish']['status']}")


def main() -> int:
    if "--fetch" in sys.argv:
        code = fetch()
        if code:
            return code
    judge()
    november()
    quality_without_revenue()
    return 0


if __name__ == "__main__":
    sys.exit(main())

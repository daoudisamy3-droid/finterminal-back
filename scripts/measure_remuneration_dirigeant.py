"""Phase 0 de D171 - la remuneration du dirigeant, une personne a la fois.

Protocole et criteres : `docs/phase0/remuneration-dirigeant.md`, ecrits avant la
premiere lecture.

    python -m scripts.measure_remuneration_dirigeant --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_remuneration_dirigeant           # relit le gel, rend C0-C4

Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque ou si `PODD`, le controle,
n'a pas repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "remuneration-dirigeant-brut.json"
OUT = ROOT / "remuneration-dirigeant.json"

FOLLOWED = ["EOG", "TMDX", "TTAN", "CRWD", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR"]
FIRST_OF_SEC_TABLE = 40
CONTROL = "PODD"

TOTAL = "ecd:PeoTotalCompAmt"
PAID = "ecd:PeoActuallyPaidCompAmt"
NAME = "ecd:PeoName"
SERVED = {TOTAL: "peo_total_comp", PAID: "peo_actually_paid_comp"}
PERSON = "ecd_IndividualAxis"
TOLERANCE = 0.01
ATTEMPTS = 3
EXCERPT_CHARS = 1500


def _panel() -> list[str]:
    import urllib.request

    request = urllib.request.Request(
        "https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": os.environ["EDGAR_IDENTITY"]},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        table = json.load(response)
    first: list[str] = []
    seen: set[int] = set()
    for key in sorted(table, key=int):
        row = table[key]
        if row["cik_str"] in seen:
            continue
        seen.add(row["cik_str"])
        first.append(row["ticker"])
        if len(first) == FIRST_OF_SEC_TABLE:
            break
    return FOLLOWED + [t for t in first if t not in FOLLOWED]


def _present(value) -> str | None:
    text = str(value)
    return None if value is None or text in ("nan", "NaT", "None", "") else text


def _fetch_one(symbol: str) -> dict:
    from edgar import Company
    from edgar.proxy.html_extractor import _find_pay_ratio_section

    from app.services import edgar as edgar_service

    filing = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filing.latest(1) if filing is not None and len(filing) else None
    if filing is None:
        return {"no_proxy": True}
    statement = filing.obj()
    frame = statement._facts_dataframe
    facts: list[dict] = []
    if frame is not None:
        for record in frame[frame["concept"].isin([TOTAL, PAID, NAME])].to_dict("records"):
            facts.append({
                "concept": record["concept"],
                "end": (_present(record.get("period_end")) or "")[:10] or None,
                "value": _present(record.get("value")),
                "numeric": _present(record.get("numeric_value")),
                "dims": {k[4:]: str(v) for k, v in record.items()
                         if k.startswith("dim_") and _present(v)},
            })
    ratio = statement.ceo_pay_ratio
    text = " ".join((_find_pay_ratio_section(
        (statement._filing_text or "").replace(" ", " ")) or "").split())
    table = edgar_service._records(statement.summary_compensation_table) or []
    served = edgar_service._records(statement.executive_compensation) or []
    return {
        "filed": str(filing.filing_date),
        "accession": filing.accession_no,
        "facts": facts,
        "served": [{"end": str(r["fiscal_year_end"])[:10],
                    **{c: _present(r.get(c)) for c in SERVED.values()}} for r in served],
        "ratio": None if ratio is None else {
            "ratio": ratio.ratio, "ceo": ratio.ceo_compensation,
            "median": ratio.median_employee_compensation},
        "ratio_excerpt": text[:EXCERPT_CHARS],
        "table": [{"name": r.get("name"), "year": _present(r.get("year")),
                   "total": _present(r.get("total"))} for r in table],
    }


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows: dict[str, dict] = {}
    for symbol in _panel():
        for attempt in range(ATTEMPTS):
            try:
                rows[symbol] = _fetch_one(symbol)
                break
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                rows[symbol] = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        sys.stdout.write(f"{symbol} {'erreur' if '_error' in rows[symbol] else 'lu'}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def rule(facts: list[dict], concept: str, end: str) -> tuple[float | None, str | None, dict]:
    """Regle R du protocole, §3 : (valeur, raison, montants non nuls par personne)."""
    people: dict[str | None, set[float]] = {}
    for fact in facts:
        if fact["concept"] == concept and fact["end"] == end and fact["numeric"] is not None:
            people.setdefault(fact["dims"].get(PERSON), set()).add(float(fact["numeric"]))
    if not people:
        return None, None, {}
    if any(len(values) > 1 for values in people.values()):
        return None, "ambiguous_peo", {}
    amounts = {who: next(iter(values)) for who, values in people.items()}
    paid = {who: v for who, v in amounts.items() if v != 0}
    if len(amounts) == 1:
        return next(iter(amounts.values())), None, paid
    if len(paid) == 1:
        return next(iter(paid.values())), None, paid
    return None, "several_peos" if paid else "ambiguous_peo", paid


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE * abs(b)


def analyse(raw: dict) -> dict:
    zeros, causes, single, changed, unwitnessed, mismatch, several = [], [], [], [], [], [], []
    read = 0
    for symbol, row in raw["symbols"].items():
        if "facts" not in row:
            continue
        read += 1
        facts = row["facts"]
        for year in row["served"]:
            for concept, column in SERVED.items():
                today = None if year[column] is None else float(year[column])
                value, reason, paid = rule(facts, concept, year["end"])
                people = {f["dims"].get(PERSON) for f in facts
                          if f["concept"] == concept and f["end"] == year["end"]}
                key = f"{symbol} {year['end']} {column}"
                if today == 0:
                    zeros.append(key)
                    causes.append((key, any(who for who in paid)))
                if len(people) == 1:
                    single.append((key, today == value))
                if reason:
                    several.append({"key": key, "reason": reason, "today": today, "people": paid})
                elif today != value:
                    totals = [float(t["total"]) for t in row["table"]
                              if t["total"] and t["year"]
                              and int(float(t["year"])) == int(year["end"][:4])]
                    witness = None
                    if column == "peo_total_comp" and totals and value is not None:
                        witness = any(_close(t, value) for t in totals)
                    changed.append({"key": key, "today": today, "rule": value,
                                    "in_page_table": witness})
        ratio = row["ratio"] or {}
        if ratio.get("ceo") is not None:
            last = max((y["end"] for y in row["served"]), default=None)
            paid = rule(facts, TOTAL, last)[2] if last else {}
            line = {"symbol": symbol, **ratio, "witnesses": sorted(paid.values()),
                    "served_last_total": next((y["peo_total_comp"] for y in row["served"]
                                               if y["end"] == last), None)}
            if not paid:
                unwitnessed.append(line)
            elif not any(_close(ratio["ceo"], v) for v in paid.values()):
                mismatch.append(line)
    control = raw["symbols"].get(CONTROL, {})
    return {
        "read_at": raw["read_at"],
        "titles_read": read,
        "not_read": {s: r for s, r in raw["symbols"].items() if "facts" not in r},
        "C0_control": {"zeros": sum(1 for k in zeros if k.startswith(CONTROL + " ")),
                       "ceo": (control.get("ratio") or {}).get("ceo")},
        "C1_zero_years": len(zeros),
        "C1_not_explained": [k for k, ok in causes if not ok],
        "zero_titles": sorted({k.split()[0] for k in zeros}),
        "C2_single": f"{sum(ok for _, ok in single)}/{len(single)}",
        "C2_broken": [k for k, ok in single if not ok],
        "C3_changed": changed,
        "C3_contradictions": [c for c in changed if c["in_page_table"] is False],
        "several": several,
        "C4_unwitnessed": unwitnessed,
        "ceo_mismatch": mismatch,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien d'ecrit\n")
            return 3
        raw = fetch()
        if "facts" not in raw["symbols"].get(CONTROL, {}):
            sys.stdout.write("controle PODD muet : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    result = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, indent=1, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

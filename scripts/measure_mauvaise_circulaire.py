"""D203-18 : une convocation extraordinaire lue a la place de la circulaire annuelle (MOD).

    python -m scripts.measure_mauvaise_circulaire --fetch    # lit la SEC, fige les deux panels
    python -m scripts.measure_mauvaise_circulaire            # rejoue le choix sur le gel
    python -m scripts.measure_mauvaise_circulaire --chain    # C2 : lit quinze circulaires en entier

Panel « 2026 » : les circulaires de 2025 et 2026, telles qu'au jour de la lecture. Panel « 2024 » :
la meme population au 31/12/2024. Protocole : docs/phase0/mauvaise-circulaire.md.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import threading
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

from app.services import governance

ROOT = Path(__file__).resolve().parent.parent / "docs" / "phase0"
RAW = ROOT / "mauvaise-circulaire-panels.json"  # `-brut.json` : le gel de la premiere regle, refusee
OUT = ROOT / "mauvaise-circulaire.json"
CHAIN = ROOT / "mauvaise-circulaire-lecture.json"
PANELS = {"2026": (2025, 2026), "2024": (2023, 2024)}
NAMED = ("MOD", "FFAI", "ANVS", "JSPR", "LKFN", "FLNT", "PGY", "FORM", "EOG", "CRWD")
FORMS = ("DEF 14A", "DEFR14A", "10-K", "10-KT")
COLUMNS = ("form", "filingDate", "accessionNumber", "isInlineXBRL", "fileNumber", "primaryDocument")
_LINE = re.compile(r"^(DEF 14A|DEFR14A)\s+.*?\s+(\d{1,10})\s+(\d{4}-\d\d-\d\d)\s+edgar/")
_ANNUAL = re.compile(r"annual\s+(?:general\s+)?(?:and\s+(?:special|extraordinary)\s+(?:general\s+)?)?meeting", re.I)
_SPECIAL = re.compile(r"(?:special|extraordinary)\s+(?:general\s+)?meeting", re.I)
_PAY_TABLE = re.compile(r"summary\s+compensation\s+table", re.I)
_turn = threading.Lock()


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]})
    for attempt in range(5):
        with _turn:  # sept requetes par seconde au plus, tous fils confondus
            time.sleep(0.14)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except OSError:
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))
    raise AssertionError


def days(a: str, b: str) -> int:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def candidates(filed: dict[int, list[tuple[str, str]]]) -> list[int]:
    """Les CIK dont une autre circulaire est a 300 jours ou moins de la derniere DEF 14A, ou apres elle."""
    found = []
    for cik, rows in filed.items():
        latest = max((d for f, d in rows if f == "DEF 14A"), default=None)
        if latest and sum(days(latest, d) <= 300 for _, d in rows) > 1:
            found.append(cik)
    return sorted(found)


def opening(cik: int, accession: str, document: str) -> dict[str, Any]:
    """Ce que le document dit de lui-meme : quelle assemblee, et un tableau de paie ou non."""
    raw = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}")
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw.decode("utf-8", "replace"))))
    return {"chars": len(text), "annual": len(_ANNUAL.findall(text[:20000])),
            "special": len(_SPECIAL.findall(text[:20000])), "pay_table": len(_PAY_TABLE.findall(text)),
            "start": text[1000:2200]}


def fetch_panel(years: tuple[int, int], tickers: dict[int, str], pool: ThreadPoolExecutor) -> dict[str, Any]:
    indexes = pool.map(lambda yq: get(f"https://www.sec.gov/Archives/edgar/full-index/{yq[0]}/QTR{yq[1]}/form.idx"),
                       [(y, q) for y in years for q in (1, 2, 3, 4)])
    filed: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for index in indexes:
        for line in index.decode("latin-1").splitlines():
            match = _LINE.match(line)
            if match and int(match[2]) in tickers:
                filed[int(match[2])].append((match[1], match[3]))
    ciks = sorted({*candidates(filed), *(cik for cik, t in tickers.items() if t in NAMED)})

    def company(cik: int) -> dict[str, Any]:
        recent = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
        keep = [i for i, form in enumerate(recent["form"]) if form in FORMS
                and f"{years[0]}-01-01" <= recent["filingDate"][i] <= f"{years[1]}-12-31"]
        return {"cik": cik, "recent": {c: [recent[c][i] for i in keep] for c in COLUMNS}}

    companies = dict(zip((tickers[cik] for cik in ciks), pool.map(company, ciks)))
    moved = [(ticker, side, c["cik"], row) for ticker, c in companies.items()
             for side, row in sides(c).items() if len(sides(c)) == 2]
    read = pool.map(lambda m: opening(m[2], m[3]["accessionNumber"], m[3]["primaryDocument"]), moved)
    documents: dict[str, dict[str, Any]] = defaultdict(dict)
    for (ticker, side, _, _), text in zip(moved, read):
        documents[ticker][side] = text
    return {"companies_with_proxy": len(filed), "companies": companies, "documents": documents}


def choices(company: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Le choix d'avant le lot (la derniere DEF 14A, sans la marque), et le courant."""
    recent = company["recent"]
    unmarked = {k: v for k, v in recent.items() if k != "isInlineXBRL"}
    index = {"cik": company["cik"], "filings": {"recent": recent}}
    return governance.select_proxy({**index, "filings": {"recent": unmarked}}), governance.select_proxy(index)


def sides(company: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Les deux lignes de l'index quand le choix change, rien sinon."""
    before, after = choices(company)
    if not before or not after or before["accession_number"] == after["accession_number"]:
        return {}
    at = company["recent"]["accessionNumber"].index
    return {side: {c: company["recent"][c][at(chosen["accession_number"])] for c in COLUMNS}
            for side, chosen in (("before", before), ("after", after))}


def analyse(panel: dict[str, Any]) -> dict[str, Any]:
    changed, kinds = {}, Counter()
    for ticker, company in panel["companies"].items():
        rows = sides(company)
        if not rows:
            before, _ = choices(company)
            marked = before and company["recent"]["isInlineXBRL"][
                company["recent"]["accessionNumber"].index(before["accession_number"])]
            kinds["sans DEF 14A dans l'index" if not before else "inchangee, balisee" if marked
                  else "inchangee, non balisee"] += 1
            continue
        kinds["changee"] += 1
        docs = panel["documents"][ticker]
        changed[ticker] = {
            "before": rows["before"]["filingDate"], "after": rows["after"]["filingDate"],
            "form": rows["after"]["form"], "gap": days(rows["before"]["filingDate"], rows["after"]["filingDate"]),
            **{f"{side}_{key}": docs[side][key] for side in ("before", "after")
               for key in ("annual", "special", "pay_table", "chars")}}
    return {
        "companies_with_proxy": panel["companies_with_proxy"], "read": len(panel["companies"]), "kinds": dict(kinds),
        "C1_to_read_by_hand": sorted(t for t, c in changed.items()
                                     if c["before_pay_table"] or c["before_annual"] >= c["before_special"]),
        "C4_not_annual": sorted(t for t, c in changed.items() if c["after_annual"] <= c["after_special"]),
        "changed": changed}


def read_both(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """La lecture que sert l'API, sur la circulaire d'avant et sur la courante."""
    from app.services import edgar

    ticker, company = item
    read = {}
    for side, chosen in zip(("before", "after"), choices(company)):
        started = time.monotonic()
        payload = edgar._fetch_governance_sync(ticker, chosen, edgar.SEC_LIMITER)
        read[side] = payload["coverage"] | {
            "seconds": round(time.monotonic() - started, 1), "filed": chosen["filed_date"],
            "years": payload["executive_compensation"]["years"],
            "degraded": payload["counters"]["degraded_fields"]}
    return ticker, read


def chain(panel: dict[str, Any]) -> dict[str, Any]:
    """C2 : les societes nommees qui changent, et dix autres a rang regulier."""
    changed = sorted(analyse(panel)["changed"])
    others = [t for t in changed if t not in NAMED]
    sample = [t for t in NAMED if t in changed] + [others[i * len(others) // 10] for i in range(10)]
    with ProcessPoolExecutor(3) as pool:  # trois lecteurs : sous le debit de la SEC, et 8 Go de memoire
        return dict(pool.map(read_both, [(t, panel["companies"][t]) for t in sample]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--chain", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        try:
            tickers: dict[int, str] = {}
            for row in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
                tickers.setdefault(row["cik_str"], row["ticker"])
            with ThreadPoolExecutor(6) as pool:
                panels = {name: fetch_panel(years, tickers, pool) for name, years in PANELS.items()}
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}) : rien ecrit\n")
            return 3
        frozen = {"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "panels": panels}
        RAW.write_text(json.dumps(frozen, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    frozen = json.loads(RAW.read_text(encoding="utf-8"))
    if args.chain:
        CHAIN.write_text(json.dumps(chain(frozen["panels"]["2026"]), indent=1) + "\n", encoding="utf-8")
        return 0
    companies = frozen["panels"]["2026"]["companies"]
    result = {"read_at": frozen["read_at"],
              "C0": {t: [c and c["filed_date"] for c in choices(companies[t])] for t in NAMED},
              "panels": {name: analyse(panel) for name, panel in frozen["panels"].items()}}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    summary = {name: {k: v for k, v in p.items() if k != "changed"} for name, p in result["panels"].items()}
    sys.stdout.write(json.dumps({"C0": result["C0"], **summary}, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

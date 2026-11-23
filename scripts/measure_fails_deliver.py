"""Phase 0 de R40 - les defauts de livraison (fails-to-deliver) de la SEC.

Protocole : `docs/phase0/fails-to-deliver.md` (ecrit et pousse avant la sonde).

    python -m scripts.measure_fails_deliver --fetch   # lit la page et les six fichiers, fige le panel
    python -m scripts.measure_fails_deliver           # relit le gel, rend C1-C9

Le gel ne garde que les lignes du panel et les comptes du marche entier : les
fichiers eux-memes (1 a 1,6 Mo chacun) ne sont pas deposes.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose (la SEC refuse un client sans contact declare), si la page ou un
fichier reste en erreur reseau apres une relecture ; sortie 3 aussi si le gel
manque.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "fails-to-deliver-brut.json"
OUT = ROOT / "fails-to-deliver.json"

PAGE = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
HOST = "https://www.sec.gov"
WINDOW = 6

US_PANEL = ["RIO", "EOG", "TMDX", "TTAN", "CRWD", "NVO", "VOXR",
            "NAVN", "RS", "MPWR", "KEX", "ARDX", "AAPL", "XOM"]
OUT_OF_SCOPE = {"AIXA.DE": "AIXTRON", "6525.T": "KOKUSAI"}
# ISIN lus au MCP `portfolio_summary` le 2026-11-23 ; CUSIP = caracteres 3 a 11.
ISIN = {"RIO": "US7672041008", "EOG": "US26875P1012", "TMDX": "US89377M1099",
        "TTAN": "US81764X1037", "CRWD": "US22788C1053", "NVO": "US6701002056",
        "VOXR": "CA92919F1036"}

HEADER = ["SETTLEMENT DATE", "CUSIP", "SYMBOL", "QUANTITY (FAILS)", "DESCRIPTION", "PRICE"]
C5_MAX_BYTES = 50_000
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _get(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": _identity() or "", "Accept-Encoding": "identity"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, b""
        except NETWORK_ERRORS:
            # Le DNS du poste tombe par moments (doctrine, 2026-11-22) : une relecture.
            if attempt == 2:
                raise
            time.sleep(5)
    raise AssertionError("inatteignable")


def _period(url: str) -> str:
    return re.search(r"cnsfails(\d{6}[ab])", url).group(1)


def list_files(html: str) -> list[str]:
    """Les liens de la page, par periode croissante, un par periode (le plus recent prefixe gagne)."""
    by_period: dict[str, str] = {}
    for u in re.findall(r'href="([^"]*cnsfails\d{6}[ab][^"]*\.zip)"', html):
        by_period[_period(u)] = u if u.startswith("http") else HOST + u
    return [by_period[p] for p in sorted(by_period)]


def parse(text: str) -> tuple[list[str] | None, list[list[str]], int]:
    """En-tete, lignes de donnees (date a 8 chiffres et six champs), lignes ecartees."""
    lines = [l for l in text.splitlines() if l.strip()]
    header = [c.strip() for c in lines[0].split("|")] if lines else None
    rows, other = [], 0
    for l in lines[1:]:
        cells = [c.strip() for c in l.split("|")]
        if len(cells) == 6 and re.fullmatch(r"\d{8}", cells[0]):
            rows.append(cells)
        else:
            other += 1
    return header, rows, other


def fetch() -> dict:
    status, page = _get(PAGE)
    if status != 200:
        raise ConnectionError(f"page {status}")
    urls = list_files(page.decode("utf-8", "replace"))[-WINDOW:]
    files = []
    for url in urls:
        status, blob = _get(url)
        f: dict = {"period": _period(url), "url": url, "status": status, "zip_bytes": len(blob)}
        files.append(f)
        if status != 200:
            continue
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = z.namelist()
            f["members"] = names
            text = z.read(names[0]).decode("latin-1")
        header, rows, other = parse(text)
        f.update({"header": header, "rows": len(rows), "other_lines": other,
                  "txt_bytes": len(text.encode("latin-1")),
                  "dates": sorted({r[0] for r in rows}),
                  "symbols": len({r[2] for r in rows}),
                  "panel": [r for r in rows if r[2] in US_PANEL],
                  "out_of_scope_by_symbol": [r for r in rows if r[2] in OUT_OF_SCOPE],
                  "out_of_scope_by_name": [r for r in rows
                                           if any(n in r[4].upper() for n in OUT_OF_SCOPE.values())]})
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "page_files": len(list_files(page.decode("utf-8", "replace"))), "files": files}


def _row_json(r: list[str]) -> dict:
    price = None if r[5] in (".", "") else float(r[5])
    return {"settlement_date": f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}", "quantity": int(r[3]), "price": price}


def _weekdays(first: str, last: str) -> list[str]:
    d, end = date.fromisoformat(first), date.fromisoformat(last)
    out = []
    while d <= end:
        if d.weekday() < 5:
            out.append(d.strftime("%Y%m%d"))
        d += timedelta(days=1)
    return out


def analyse(raw: dict) -> dict:
    files = raw["files"]
    ok = [f for f in files if f["status"] == 200 and f.get("header") == HEADER]
    panel_rows = [r for f in ok for r in f["panel"]]

    per_symbol: dict[str, dict] = {}
    c3_disagree = []
    for sym in US_PANEL:
        rows = [r for r in panel_rows if r[2] == sym]
        cusips = sorted({r[1] for r in rows})
        expected = ISIN[sym][2:11] if sym in ISIN else None
        if len(cusips) > 1 or (expected and cusips and cusips != [expected]):
            c3_disagree.append({"symbol": sym, "cusips": cusips, "from_isin": expected})
        per_symbol[sym] = {
            "rows": len(rows), "cusips": cusips, "cusip_from_isin": expected,
            "max_quantity": max((int(r[3]) for r in rows), default=None),
            "days_with_fails": len({r[0] for r in rows}),
        }

    covered = sorted({d for f in ok for d in f["dates"]})
    missing_weekdays = (sorted(set(_weekdays(f"{covered[0][:4]}-{covered[0][4:6]}-{covered[0][6:]}",
                                             f"{covered[-1][:4]}-{covered[-1][4:6]}-{covered[-1][6:]}"))
                               - set(covered)) if covered else [])

    # C5 : un an = la fenetre de trois mois, extrapolee par 4 sur le pire titre.
    worst_sym = max(US_PANEL, key=lambda s: per_symbol[s]["rows"])
    worst = [_row_json(r) for r in panel_rows if r[2] == worst_sym]
    worst_bytes = len(json.dumps(worst, separators=(",", ":")).encode("utf-8"))
    rows_window = sum(f["rows"] for f in ok)
    priced = [r for r in panel_rows if r[5] not in (".", "")]
    last = covered[-1] if covered else None
    read = raw["read_at"][:10]
    return {
        "read_at": raw["read_at"],
        "page_files": raw["page_files"],
        "files": [{k: f.get(k) for k in ("period", "url", "status", "zip_bytes", "txt_bytes", "rows",
                                         "other_lines", "symbols", "members")}
                  | {"dates": len(f.get("dates", [])), "first": (f.get("dates") or [None])[0],
                     "last": (f.get("dates") or [None])[-1]} for f in files],
        "per_symbol": per_symbol,
        "C1_read": f"{len(ok)}/{WINDOW}",
        "C1_pass": len(ok) == WINDOW,
        "C2_with_rows": f"{sum(1 for s in per_symbol.values() if s['rows'])}/{len(US_PANEL)}",
        "C2_without_rows": [s for s, v in per_symbol.items() if not v["rows"]],
        "C3_disagreements": c3_disagree,
        "C3_pass": not c3_disagree,
        "C4_dates_per_file": {f["period"]: len(f.get("dates", [])) for f in ok},
        "C4_weekdays_missing": missing_weekdays,
        "C5_worst": {"symbol": worst_sym, "rows_window": len(worst), "bytes_window": worst_bytes,
                     "bytes_year_estimate": worst_bytes * 4},
        "C5_pass": worst_bytes * 4 < C5_MAX_BYTES,
        "C6_rows_per_file": {f["period"]: f["rows"] for f in ok},
        "C6_rows_year_estimate": rows_window * 4,
        "C7_price_dot": f"{len(panel_rows) - len(priced)}/{len(panel_rows)}",
        "C8_by_symbol": sum(len(f["out_of_scope_by_symbol"]) for f in ok),
        "C8_by_name": sorted({(r[1], r[2], r[4]) for f in ok for r in f["out_of_scope_by_name"]}),
        "C9_last_settlement": last,
        "C9_lag_days": (date.fromisoformat(read) - date(int(last[:4]), int(last[4:6]), int(last[6:]))).days
        if last else None,
    }


SUMMARY = ("C1_read", "C1_pass", "C2_with_rows", "C2_without_rows", "C3_disagreements", "C3_pass",
           "C4_dates_per_file", "C4_weekdays_missing", "C5_worst", "C5_pass", "C6_rows_per_file",
           "C6_rows_year_estimate", "C7_price_dot", "C8_by_symbol", "C8_by_name",
           "C9_last_settlement", "C9_lag_days")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        try:
            raw = fetch()
        except NETWORK_ERRORS as exc:
            sys.stdout.write(f"SEC injoignable ({type(exc).__name__}) : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

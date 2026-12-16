"""D212 : un pourcentage servi comme un nombre de voix (KO, AXTI, HIW).

    python -m scripts.measure_voix_pourcentages --fetch   # lit la SEC, fige les tableaux
    python -m scripts.measure_voix_pourcentages           # analyse le gel

Chaque tableau gele est lu deux fois, par `meeting_votes` d'avant le lot (`BEFORE`) et par le
courant. Protocole et criteres : docs/phase0/voix-pourcentages.md.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services import meeting_votes

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "docs" / "phase0" / "voix-pourcentages-brut.json"
OUT = ROOT / "docs" / "phase0" / "voix-pourcentages.json"
PAGES = ROOT / "mesures" / "d212"  # documents deja lus, non commites
BEFORE = "da754204"
CONTROL = "KO"
PANELS = {"vu": slice(0, 2500, 5), "neuf": slice(2, 2500, 5)}
EXTRA = {"vu": (CONTROL, "ORI"), "neuf": ()}

_lock, _last = threading.Lock(), [0.0]


def _get(url: str) -> bytes:
    headers = {"User-Agent": os.environ.get("SEC_EDGAR_USER_AGENT") or os.environ["EDGAR_IDENTITY"]}
    for attempt in range(4):
        with _lock:
            time.sleep(max(0.0, _last[0] + 0.15 - time.monotonic()))
            _last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise
        except OSError:
            pass
        time.sleep(3 * (attempt + 1))
    raise OSError("SEC muette")


def _page(panel: str, symbol: str, cik: int) -> dict[str, Any]:
    path = PAGES / panel / f"{symbol}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    subs = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    selection, reason = meeting_votes.select_filing(subs)
    page: dict[str, Any] = {"symbol": symbol, "reason": reason}
    if selection:
        html = _get(selection["document_url"]).decode("utf-8", "replace")
        page |= {"selection": selection, "html": html}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(page), encoding="utf-8")
    return page


def _ballot_like(rows: list[list[str]]) -> bool:
    """Parle de voix pour et contre (ou retenues) et porte au moins deux nombres."""
    text = " ".join(c for r in rows for c in r).lower()
    numbers = [c for r in rows for c in r if (meeting_votes._value(c) or ("",))[0] == "n"]
    return "for" in text and ("against" in text or "withh" in text) and len(numbers) >= 2


def _freeze(page: dict[str, Any]) -> dict[str, Any]:
    from bs4 import BeautifulSoup

    if "html" not in page:
        return {"reason": page["reason"]}
    tables = [meeting_votes._rows_of(t) for t in BeautifulSoup(page["html"], "lxml").find_all("table")]
    return {"url": page["selection"]["document_url"], "tables": [t for t in tables if _ballot_like(t)]}


def fetch() -> dict[str, Any]:
    warnings.simplefilter("ignore")
    names: dict[int, str] = {}
    for row in json.loads(_get("https://www.sec.gov/files/company_tickers.json")).values():
        names.setdefault(row["cik_str"], row["ticker"])
    ranked = [(symbol, cik) for cik, symbol in names.items()]

    def one(panel: str, symbol: str, cik: int) -> dict[str, Any]:
        try:
            return _freeze(_page(panel, symbol, cik))
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            return {"_error": type(exc).__name__}

    frozen: dict[str, dict] = {}
    with ThreadPoolExecutor(4) as pool:
        for panel, ranks in PANELS.items():
            chosen = dict(ranked[ranks] + [r for r in ranked if r[0] in EXTRA[panel]])
            rows = pool.map(lambda item, p=panel: one(p, *item), chosen.items())
            frozen[panel] = dict(zip(chosen, rows))
            sys.stdout.write(f"{panel} {len(chosen)}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": frozen}


def _before() -> types.ModuleType:
    source = subprocess.run(["git", "show", BEFORE + ":app/services/meeting_votes.py"], cwd=ROOT,
                            capture_output=True, check=True).stdout.decode("utf-8")
    module = types.ModuleType("meeting_votes_before")
    exec(compile(source, "meeting_votes_before", "exec"), module.__dict__)  # noqa: S102 - notre code
    return module


NUMBERS = (*meeting_votes._VOTE_KINDS, "pct_published")


def _results(module: types.ModuleType, rows: list[list[str]]) -> tuple[list[dict], int, bool]:
    read = module.read_table(rows)
    if read is None:
        return [], 0, False
    return read.get("results", []), read.get("unaligned", 0), True


def analyse(rows: dict[str, dict], before: types.ModuleType) -> dict[str, Any]:
    changed, lost, unwritten, mixed, gained, unread = [], [], [], [], {}, {}
    count = {"filings": 0, "tables": 0, "results_before": 0, "results_after": 0}
    for symbol, row in rows.items():
        count["filings"] += "tables" in row
        for table in row.get("tables", []):
            count["tables"] += 1
            old, _, was_read = _results(before, table)
            new, skipped, is_read = _results(meeting_votes, table)
            count["results_before"] += len(old)
            count["results_after"] += len(new)
            if not is_read:
                unread[symbol] = unread.get(symbol, 0) + 1
            if is_read and not was_read:
                gained.setdefault(symbol, []).append([table, [{k: r[k] for k in NUMBERS} for r in new]])
            elif len(old) == len(new):
                for a, b in zip(old, new):
                    diff = {k: [a[k], b[k]] for k in NUMBERS if a[k] != b[k]}
                    if diff:
                        changed.append([symbol, b["label"], diff])
            else:
                lost.append([symbol, len(old), len(new), skipped,
                             [r["label"] for r in old if r["label"] not in {n["label"] for n in new}]])
            written = {meeting_votes._value(c)[1] for r in table
                       for c in meeting_votes._merge_percent_signs(r) if meeting_votes._value(c)}
            for r in new:
                votes = [r[k] for k in meeting_votes._VOTE_KINDS if r[k] is not None]
                unwritten += [[symbol, r["label"], r[k]] for k in NUMBERS if r[k] not in written | {None}]
                if max(votes, default=0) > 100_000 and any(v != int(v) and v < 100 for v in votes):
                    mixed.append([symbol, r["label"], votes])
    return {**count, "C1_changed_symbols": sorted({c[0] for c in changed}), "C1_changed": changed,
            "C2_not_in_table": unwritten, "C3_row_count_differs": lost, "C4_decimal_under_100": mixed,
            "gained_symbols": {s: len(g) for s, g in gained.items()},
            "gained_first": {s: g[0] for s, g in gained.items()}, "tables_still_unread": unread}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--panel", choices=PANELS, help="n'affiche que ce panel, n'ecrit rien")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not (os.environ.get("SEC_EDGAR_USER_AGENT") or os.environ.get("EDGAR_IDENTITY")):
            sys.stdout.write("aucune identite SEC : rien ecrit\n")
            return 3
        raw = fetch()
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 10
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if not RAW.exists():
        sys.stdout.write("gel absent\n")
        return 3
    panels = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    before = _before()
    if args.panel:
        sys.stdout.write(json.dumps(analyse(panels[args.panel], before), ensure_ascii=False, indent=1) + "\n")
        return 0
    result = {panel: analyse(rows, before) for panel, rows in panels.items()}
    result["C0_control"] = [
        {k: r[k] for k in ("label", *NUMBERS)} for t in panels["vu"][CONTROL]["tables"]
        for r in _results(meeting_votes, t)[0]]
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write("ecrit\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

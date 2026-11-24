"""Phase 0 de R47 - les sections du 10-K sous forme reduite.

Protocole : `docs/phase0/sections-10k.md` (ecrit et pousse avant la
lecture, `40f1ae2`).

    python -m scripts.measure_sections_10k --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_sections_10k           # relit le gel, rend S1-S4, P1-P2, C1-C3

Le gel porte, par emetteur, les deux 10-K les plus recents (sans 10-K/A) et,
pour les items 1, 1A, 1C, 7, 7A, la longueur du texte rendu par edgartools,
relue sur un second objet `TenK` ; pour 1, 1A et 7 les paragraphes en
empreinte ; pour 1A le debut de chaque paragraphe.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, si un titre reste en erreur reseau, ou si le gel manque.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "sections-10k-brut.json"
OUT = ROOT / "sections-10k.json"

FOLLOWED = ["EOG", "TMDX", "TTAN", "CRWD", "NAVN", "RS", "MPWR", "KEX", "ARDX"]
WITNESSES = ["AAPL", "MSFT", "BA", "RTX", "KO", "PLTR"]
PANEL = FOLLOWED + WITNESSES

ITEMS = ["1", "1A", "1C", "7", "7A"]
PARA_ITEMS = ["1", "1A", "7"]
HEAD_ITEM = "1A"

# §3 du protocole, fixe avant la lecture.
MIN_PARA_CHARS = 40
MIN_SECTION_CHARS = 1_000
OVERFLOW_SHARE = 0.50
HEAD_CHARS = 160
HASH_CHARS = 12

# §4.
S1_MIN = 24
S2_MIN = 7
P1_MIN_PARAS = 20
P1_SHARE = 0.90
P2_LOW, P2_HIGH = 0.05, 0.99
P2_SHARE = 0.80
C1_JOB_SECONDS = 5.0
C2_MAX_BYTES = 5_000
C3_CAP_BYTES = 30_000

NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def paragraphs(text: str | None) -> list[str]:
    """§3 : coupe sur les sauts de ligne, espaces reduits, 40 caracteres au moins."""
    out = []
    for line in (text or "").splitlines():
        p = re.sub(r"\s+", " ", line.replace("\xa0", " ")).strip()
        if len(p) >= MIN_PARA_CHARS:
            out.append(p)
    return out


def fingerprint(p: str) -> str:
    return hashlib.sha1(p.encode("utf-8")).hexdigest()[:HASH_CHARS]


def _item_text(tk, item: str) -> tuple[str | None, str | None]:
    try:
        t = tk[f"Item {item}"]
    except Exception as exc:  # edgartools leve ou rend None selon l'item : les deux sont nommes
        return None, type(exc).__name__
    return (t if t and t.strip() else None), None


def _read_filing(filing) -> dict:
    from edgar.company_reports import TenK

    t0 = time.perf_counter()
    html = filing.html()
    full = filing.text() or ""
    t_dl = time.perf_counter() - t0
    t0 = time.perf_counter()
    tk = TenK(filing)
    texts = {it: _item_text(tk, it) for it in ITEMS}
    t_parse = time.perf_counter() - t0
    tk2 = TenK(filing)  # relu sur un second objet : S4
    row: dict = {
        "cik": int(filing.cik), "accession_no": filing.accession_no,
        "filing_date": str(filing.filing_date),
        "period": str(getattr(filing, "period_of_report", None) or "") or None,
        "primary_document": getattr(filing, "primary_document", None),
        "html_chars": len(html or ""), "text_chars": len(full),
        "download_seconds": round(t_dl, 3), "parse_seconds": round(t_parse, 3), "items": {},
    }
    for it in ITEMS:
        text, err = texts[it]
        again, _ = _item_text(tk2, it)
        cell: dict = {"chars": len(text) if text else None,
                      "chars_reread": len(again) if again else None, "error": err}
        if it in PARA_ITEMS and text:
            paras = paragraphs(text)
            cell["paragraphs"] = [[fingerprint(p), len(p)] for p in paras]
            if it == HEAD_ITEM:
                cell["heads"] = [p[:HEAD_CHARS] for p in paras]
        row["items"][it] = cell
    return row


def fetch() -> dict:
    import edgar
    from edgar import Company, set_identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            filings = Company(sym).get_filings(form="10-K", amendments=False)
            picked = [filings[i] for i in range(min(2, len(filings)))] if filings else []
            rows[sym] = {"tenk_count": len(filings) if filings else 0,
                         "filings": [_read_filing(f) for f in picked]}
        except NETWORK_ERRORS as exc:
            rows[sym] = {"_error": f"network: {type(exc).__name__}: {exc}"[:300]}
        except Exception as exc:  # un titre que la SEC ne connait pas est une ligne, pas un arret
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"[:300]}
        sys.stdout.write(f"{sym} {rows[sym].get('_error') or len(rows[sym]['filings'])}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "edgartools": getattr(edgar, "__version__", None), "symbols": rows}


# ------------------------------------------------------------------- analyse


def _read(cell: dict | None) -> bool:
    return bool(cell) and (cell.get("chars") or 0) >= MIN_SECTION_CHARS


def _overflows(f: dict) -> list[str]:
    total = f.get("text_chars") or 0
    if not total:
        return ["text_missing"]
    out = [it for it, c in f["items"].items() if (c.get("chars") or 0) > OVERFLOW_SHARE * total]
    if sum(f["items"][it].get("chars") or 0 for it in ("1", "1A", "7")) > total:
        out.append("sum_1_1A_7")
    return out


def compare(n: dict, n1: dict, item: str) -> dict | None:
    """§3 : repris et nouveaux de N contre N-1, pour un item."""
    a, b = n["items"].get(item) or {}, n1["items"].get(item) or {}
    if not (_read(a) and _read(b)) or "paragraphs" not in a or "paragraphs" not in b:
        return None
    before = {h for h, _ in b["paragraphs"]}
    new_idx = [i for i, (h, _) in enumerate(a["paragraphs"]) if h not in before]
    total = len(a["paragraphs"])
    kept = total - len(new_idx)
    return {"chars": a["chars"], "chars_previous": b["chars"],
            "chars_pct": round(100 * (a["chars"] - b["chars"]) / b["chars"], 1),
            "paragraphs": total, "paragraphs_previous": len(b["paragraphs"]),
            "kept": kept, "new": len(new_idx),
            "kept_share": round(kept / total, 3) if total else None, "new_index": new_idx}


def _block(sym: str, n: dict, n1: dict | None) -> dict:
    """§4 C2 : ce qu'une route ajouterait pour un titre, sans les debuts."""
    def link(f):
        acc = f["accession_no"]
        return (f"https://www.sec.gov/Archives/edgar/data/{f.get('cik')}/{acc.replace('-', '')}/"
                f"{f.get('primary_document') or ''}")
    items = {}
    for it in ("1", "1A", "7"):
        c = compare(n, n1, it) if n1 else None
        if c:
            c = {k: v for k, v in c.items() if k != "new_index"}
        items[it] = c or {"chars": (n["items"].get(it) or {}).get("chars")}
    return {"symbol": sym, "latest": {"filing_date": n["filing_date"], "period": n["period"],
                                      "accession_no": n["accession_no"], "url": link(n)},
            "previous": ({"filing_date": n1["filing_date"], "period": n1["period"],
                          "accession_no": n1["accession_no"], "url": link(n1)} if n1 else None),
            "items": items, "basis": "paragraphs_verbatim"}


def analyse(raw: dict) -> dict:
    rows: dict[str, dict] = {}
    s1 = s4_ok = s4_all = 0
    s2: list[str] = []
    overflows: dict[str, list] = {}
    pairs_1a: dict[str, dict] = {}
    secs: list[float] = []
    for sym, row in raw["symbols"].items():
        if row.get("_error"):
            rows[sym] = {"error": row["_error"]}
            continue
        fs = row["filings"]
        for f in fs:
            secs.append(round(f["download_seconds"] + f["parse_seconds"], 3))
            ov = _overflows(f)
            if ov:
                overflows[f"{sym} {f['filing_date']}"] = ov
            for c in f["items"].values():
                s4_all += 1
                s4_ok += c.get("chars") == c.get("chars_reread")
        n = fs[0] if fs else None
        n1 = fs[1] if len(fs) > 1 else None
        cells = {it: (n["items"].get(it) or {}).get("chars") if n else None for it in ITEMS}
        read_cells = sum(1 for it in ("1", "1A", "7") if n and _read(n["items"].get(it)))
        if sym in FOLLOWED:
            s1 += read_cells
        cmp = {it: compare(n, n1, it) for it in ("1", "1A", "7")} if n and n1 else {}
        if cmp.get("1A"):
            pairs_1a[sym] = cmp["1A"]
            if sym in FOLLOWED:
                s2.append(sym)
        new_heads = []
        if cmp.get("1A"):
            heads = n["items"]["1A"].get("heads") or []
            new_heads = [heads[i] for i in cmp["1A"]["new_index"]]
        rows[sym] = {
            "tenk_count": row["tenk_count"],
            "latest": n and {"filing_date": n["filing_date"], "period": n["period"]},
            "previous": n1 and {"filing_date": n1["filing_date"], "period": n1["period"]},
            "chars": cells, "read_1_1A_7": read_cells,
            "compare": {it: ({k: v for k, v in c.items() if k != "new_index"} if c else None)
                        for it, c in cmp.items()},
            "errors": {it: (n["items"].get(it) or {}).get("error") for it in ITEMS} if n else None,
            "block_bytes": len(json.dumps(_block(sym, n, n1), separators=(",", ":"),
                                          ensure_ascii=False).encode("utf-8")) if n else None,
            "new_heads_bytes": len(json.dumps(new_heads, separators=(",", ":"),
                                              ensure_ascii=False).encode("utf-8")),
            "new_heads_first3": new_heads[:3],
        }
    p1 = [s for s, c in pairs_1a.items() if c["paragraphs"] >= P1_MIN_PARAS]
    p2 = [s for s, c in pairs_1a.items() if c["kept_share"] is not None
          and P2_LOW <= c["kept_share"] <= P2_HIGH]
    followed_pairs = {s: pairs_1a[s] for s in FOLLOWED if s in pairs_1a}
    by_new = sorted(followed_pairs, key=lambda s: (followed_pairs[s]["new"], s))
    p3_draw = ([by_new[0], by_new[len(by_new) // 2], by_new[-1]] if by_new else [])
    ok = {s: r for s, r in rows.items() if "error" not in r and r["block_bytes"] is not None}
    heaviest = max(ok.items(), key=lambda kv: kv[1]["block_bytes"], default=(None, {}))
    heads_f = {s: rows[s]["new_heads_bytes"] for s in FOLLOWED if s in ok}
    heads_worst = max(heads_f.items(), key=lambda kv: kv[1], default=(None, None))
    median = round(statistics.median(secs), 2) if secs else None
    return {
        "read_at": raw["read_at"], "edgartools": raw.get("edgartools"), "rows": rows,
        "S1_cells": f"{s1}/{3 * len(FOLLOWED)}", "S1_pass": s1 >= S1_MIN,
        "S2_followed_pairs": f"{len(s2)}/{len(FOLLOWED)}", "S2_pass": len(s2) >= S2_MIN,
        "S2_missing": sorted(set(FOLLOWED) - set(s2)),
        "S3_overflows": overflows, "S3_pass": not overflows,
        "S4_stable": f"{s4_ok}/{s4_all}", "S4_pass": s4_all > 0 and s4_ok == s4_all,
        "P1_pairs": f"{len(p1)}/{len(pairs_1a)}",
        "P1_pass": bool(pairs_1a) and len(p1) / len(pairs_1a) >= P1_SHARE,
        "P2_pairs": f"{len(p2)}/{len(pairs_1a)}",
        "P2_pass": bool(pairs_1a) and len(p2) / len(pairs_1a) >= P2_SHARE,
        "P2_kept_share": {s: c["kept_share"] for s, c in pairs_1a.items()},
        "P3_draw": p3_draw,
        "C1_median_seconds": median, "C1_worst_seconds": max(secs) if secs else None,
        "C1_job_only": median is not None and median > C1_JOB_SECONDS,
        "C2_heaviest": {"symbol": heaviest[0], "bytes": heaviest[1].get("block_bytes")},
        "C2_pass": heaviest[0] is not None and heaviest[1]["block_bytes"] <= C2_MAX_BYTES,
        "C3_worst_followed": {"symbol": heads_worst[0], "bytes": heads_worst[1]},
        "C3_needs_cap": heads_worst[1] is not None and heads_worst[1] > C3_CAP_BYTES,
    }


SUMMARY = ("S1_cells", "S1_pass", "S2_followed_pairs", "S2_pass", "S2_missing", "S3_overflows",
           "S3_pass", "S4_stable", "S4_pass", "P1_pairs", "P1_pass", "P2_pairs", "P2_pass",
           "P2_kept_share", "P3_draw", "C1_median_seconds", "C1_worst_seconds", "C1_job_only",
           "C2_heaviest", "C2_pass", "C3_worst_followed", "C3_needs_cap")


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
        if any(str(r.get("_error", "")).startswith("network") for r in raw["symbols"].values()):
            sys.stdout.write("un titre reste en erreur reseau : rien d'ecrit\n")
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

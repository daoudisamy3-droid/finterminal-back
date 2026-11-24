"""Phase 0 de R47-0b - la regle de bornes des sections du 10-K.

Protocole : `docs/phase0/sections-10k.md` §7 (ecrit et pousse avant la
lecture, `d31eb6a`). Regle tiree de 17 CFR 229.105(b)
(`docs/sources/ecfr-17-cfr-229-105-2026-11-24.md`).

    python -m scripts.measure_sections_10k_bornes --fetch   # lit la SEC, fige le panel neuf
    python -m scripts.measure_sections_10k_bornes           # rejoue B1 sur le gel de R47-0, B2-B5 sur le neuf

Sortie 3 sans rien ecrire si aucun contact SEC n'est pose, si un titre reste
en erreur reseau, ou si un gel manque.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone

from scripts import measure_sections_10k as r0

RAW = r0.ROOT / "sections-10k-bornes-brut.json"
OUT = r0.ROOT / "sections-10k-bornes.json"

# §7.2 : panel de measure_trimestriels_10q_apparies sans NAVN et MSFT, plus le
# panel B de measure_cotation_watchlist sans HD.
PANEL = ["JNJ", "XOM", "PG", "HD", "CAT", "NUE", "NEE", "PLD", "VZ", "JPM",
         "NVDA", "WMT", "CRM", "AVGO", "ORCL"]

# §7.1, fixe avant la lecture.
SUMMARY_WORD = re.compile(r"\bsummary\b", re.IGNORECASE)
SUMMARY_PARAS = 5
FLOOR_CHARS = 15 * 2_000  # plus de 15 pages, 2 000 caracteres par page au moins
REFUSED_WITH_1A = ("1A", "1")

# §7.2 : ce que le gel garde pour juger a la main.
HEAD_PARAS = 10
RISK_WORDS = re.compile(r"risk factors", re.IGNORECASE)
RISK_HEADS_MAX = 10

# §7.3 B3 : ce qui se relit a la main.
B3_ITEM1_CHARS = 150_000

B1_EXPECTED = {"NAVN": "summary_only"}

# Mesure du 2026-11-24 vers 08:50 UTC : 7 titres sur 15 sortis en
# `AttributeError: 'NoneType' object has no attribute 'download'` (edgartools
# rend None quand la page ne vient pas), PG relu sans erreur une minute apres.
# Un titre en erreur se relit ; s'il le reste, rien ne s'ecrit (le panel est fixe).
RETRIES = 2
RETRY_PAUSE_SECONDS = 20


def refusal(f: dict) -> dict[str, str]:
    """§7.1 : les items d'un 10-K refuses, et la cause. Vide si rien n'est refuse."""
    cell = f["items"].get("1A") or {}
    chars = cell.get("chars") or 0
    if not (r0.MIN_SECTION_CHARS <= chars < FLOOR_CHARS):
        return {}
    heads = (cell.get("heads") or [])[:SUMMARY_PARAS]
    if not any(SUMMARY_WORD.search(h) for h in heads):
        return {}
    return {it: "summary_only" for it in REFUSED_WITH_1A}


def _read_filing(filing) -> dict:
    from edgar.company_reports import TenK

    t0 = time.perf_counter()
    html = filing.html()
    full = filing.text() or ""
    t_dl = time.perf_counter() - t0
    t0 = time.perf_counter()
    tk = TenK(filing)
    texts = {it: r0._item_text(tk, it) for it in r0.ITEMS}
    t_parse = time.perf_counter() - t0
    tk2 = TenK(filing)
    row: dict = {
        "cik": int(filing.cik), "accession_no": filing.accession_no,
        "filing_date": str(filing.filing_date),
        "period": str(getattr(filing, "period_of_report", None) or "") or None,
        "primary_document": getattr(filing, "primary_document", None),
        "html_chars": len(html or ""), "text_chars": len(full),
        "download_seconds": round(t_dl, 3), "parse_seconds": round(t_parse, 3), "items": {},
    }
    for it in r0.ITEMS:
        text, err = texts[it]
        again, _ = r0._item_text(tk2, it)
        cell: dict = {"chars": len(text) if text else None,
                      "chars_reread": len(again) if again else None, "error": err}
        if text and it == "1A":
            paras = r0.paragraphs(text)
            cell["paragraph_count"] = len(paras)
            cell["heads"] = [p[:r0.HEAD_CHARS] for p in paras[:HEAD_PARAS]]
        if text and it == "1":
            hits = [(i, p[:r0.HEAD_CHARS]) for i, p in enumerate(r0.paragraphs(text))
                    if RISK_WORDS.search(p)]
            cell["paragraph_count"] = len(r0.paragraphs(text))
            cell["risk_heads"] = [[i, h] for i, h in hits[:RISK_HEADS_MAX]]
            cell["risk_heads_total"] = len(hits)
        row["items"][it] = cell
    return row


def _read_one(filing) -> dict:
    """Un 10-K illisible est une ligne nommee, pas un titre perdu.

    Mesure du 2026-11-24 entre 08:55 et 09:00 UTC : le 10-K 2025 de NUE
    (0000950170-25-028427) sort quatre fois en `'NoneType' ... 'download'` a
    `filing.html()` (edgartools ne trouve pas de document principal sur sa
    page d'index), quand son 10-K 2026 se lit ; relu sans erreur a 09:05.
    Sans cette ligne, un seul depot perdu jetait les 29 autres."""
    try:
        return _read_filing(filing)
    except Exception as exc:  # nomme, puis relu au passage suivant
        return {"accession_no": filing.accession_no, "filing_date": str(filing.filing_date),
                "_error": f"{type(exc).__name__}: {exc}"[:300]}


def _read_symbol(Company, sym: str) -> dict:
    try:
        filings = Company(sym).get_filings(form="10-K", amendments=False)
        picked = [filings[i] for i in range(min(2, len(filings)))] if filings else []
        return {"tenk_count": len(filings) if filings else 0,
                "filings": [_read_one(f) for f in picked]}
    except r0.NETWORK_ERRORS as exc:
        return {"_error": f"network: {type(exc).__name__}: {exc}"[:300]}
    except Exception as exc:  # nomme, puis relu : edgartools masque une panne en None
        return {"_error": f"{type(exc).__name__}: {exc}"[:300]}


def _incomplete(row: dict) -> bool:
    return bool(row.get("_error")) or any(f.get("_error") for f in row.get("filings") or [])


def fetch() -> dict:
    import edgar
    from edgar import Company, set_identity

    set_identity(r0._identity())
    rows: dict[str, dict] = {}
    for attempt in range(1 + RETRIES):
        todo = [s for s in PANEL if s not in rows or _incomplete(rows[s])]
        if not todo:
            break
        if attempt:
            time.sleep(RETRY_PAUSE_SECONDS)
        for sym in todo:
            rows[sym] = _read_symbol(Company, sym)
            bad = [f["filing_date"] for f in rows[sym].get("filings") or [] if f.get("_error")]
            sys.stdout.write(f"{sym} {rows[sym].get('_error') or len(rows[sym]['filings'])}"
                             f"{' illisible ' + ','.join(bad) if bad else ''}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "edgartools": getattr(edgar, "__version__", None), "symbols": rows}


# ------------------------------------------------------------------- analyse


def _readable(raw: dict):
    """(symbole, 10-K) de chaque depot lu ; un 10-K illisible est compte dans `errors`."""
    for sym, row in raw["symbols"].items():
        for f in row.get("filings") or []:
            if not f.get("_error"):
                yield sym, f


def refusals(raw: dict) -> dict[str, dict]:
    """Chaque 10-K refuse d'un gel, `SYM date` -> {item: cause}."""
    out = {}
    for sym, f in _readable(raw):
        r = refusal(f)
        if r:
            out[f"{sym} {f['filing_date']}"] = r
    return out


def b1(raw_r0: dict) -> dict:
    """§7.3 B1 : sur le gel de R47-0, NAVN refuse et personne d'autre."""
    refused = refusals(raw_r0)
    filings = sum(len(r.get("filings") or []) for r in raw_r0["symbols"].values())
    navn = [k for k in refused if k.split()[0] == "NAVN"]
    latest = raw_r0["symbols"]["NAVN"]["filings"][0]["filing_date"]
    others = {k: v for k, v in refused.items() if k.split()[0] not in B1_EXPECTED}
    return {"filings": filings, "refused": refused,
            "navn_latest_refused": f"NAVN {latest}" in navn, "others_refused": others,
            "pass": f"NAVN {latest}" in navn and not others}


def to_review(raw: dict) -> dict[str, dict]:
    """§7.3 B3 : les 10-K du panel neuf a relire a la main, avec ce qu'il faut voir."""
    out = {}
    for sym, f in _readable(raw):
        a = f["items"].get("1A") or {}
        one = f["items"].get("1") or {}
        short_1a = r0.MIN_SECTION_CHARS <= (a.get("chars") or 0) < FLOOR_CHARS
        long_1 = (one.get("chars") or 0) > B3_ITEM1_CHARS
        if short_1a or long_1:
            out[f"{sym} {f['filing_date']}"] = {
                "why": [w for w, on in (("1A_under_floor", short_1a), ("1_over_150k", long_1)) if on],
                "chars_1": one.get("chars"), "chars_1A": a.get("chars"),
                "refused": refusal(f) or None, "heads_1A": (a.get("heads") or [])[:SUMMARY_PARAS],
                "risk_heads_1": one.get("risk_heads"),
                "risk_heads_1_total": one.get("risk_heads_total"),
            }
    return out


def analyse(raw_r0: dict, raw: dict) -> dict:
    stable = total = 0
    secs: list[float] = []
    chars: dict[str, dict] = {}
    errors = {s: r["_error"] for s, r in raw["symbols"].items() if r.get("_error")}
    errors.update({f"{s} {f['filing_date']}": f["_error"] for s, r in raw["symbols"].items()
                   for f in r.get("filings") or [] if f.get("_error")})
    for sym, f in _readable(raw):
        secs.append(round(f["download_seconds"] + f["parse_seconds"], 3))
        for c in f["items"].values():
            total += 1
            stable += c.get("chars") == c.get("chars_reread")
        chars[f"{sym} {f['filing_date']}"] = {it: c.get("chars") for it, c in f["items"].items()}
    return {
        "read_at": raw["read_at"], "edgartools": raw.get("edgartools"),
        "B1": b1(raw_r0),
        "B2_refused": refusals(raw),
        "B3_to_review": to_review(raw),
        "B4_stable": f"{stable}/{total}", "B4_pass": total > 0 and stable == total,
        "B5_median_seconds": round(statistics.median(secs), 2) if secs else None,
        "B5_worst_seconds": max(secs) if secs else None,
        "filings": len(secs), "errors": errors, "chars": chars,
    }


SUMMARY = ("filings", "errors", "B4_stable", "B4_pass", "B5_median_seconds", "B5_worst_seconds")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not r0._identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        try:
            raw = fetch()
        except r0.NETWORK_ERRORS as exc:
            sys.stdout.write(f"SEC injoignable ({type(exc).__name__}) : rien d'ecrit\n")
            return 3
        if any(r.get("_error") for r in raw["symbols"].values()):
            sys.stdout.write("un titre reste en erreur apres relecture : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for path in (r0.RAW, RAW):
        if not path.exists():
            sys.stdout.write("gel absent : " + str(path) + "\n")
            return 3
    res = analyse(json.loads(r0.RAW.read_text(encoding="utf-8")),
                  json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(f"B1_pass: {json.dumps(res['B1']['pass'])} refused: "
                     f"{json.dumps(res['B1']['refused'], ensure_ascii=True)}\n")
    sys.stdout.write(f"B2_refused: {json.dumps(res['B2_refused'], ensure_ascii=True)}\n")
    sys.stdout.write(f"B3_to_review: {json.dumps(sorted(res['B3_to_review']), ensure_ascii=True)}\n")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

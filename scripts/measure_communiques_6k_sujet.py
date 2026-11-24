"""Phase 0 de R45-0b - la regle d'extraction du sujet d'un 6-K.

Protocole : `docs/phase0/communiques-6k.md` §6 (ecrit et pousse avant la
relecture, `979adc9`) ; la regle amendee de R45-0c au §8 (`c5ea7a8`).

    python -m scripts.measure_communiques_6k_sujet --fetch   # lit les documents, fige
    python -m scripts.measure_communiques_6k_sujet           # rejoue la regle, rend D1-D4
    python -m scripts.measure_communiques_6k_sujet --rule c  # R45-0c, sans reseau

Le gel part de celui de R45-0 (`communiques-6k-brut.json`) : pour chaque 6-K
dont la page d'index est figee, le document du sujet (§2) est relu, chronometre
seul, et ses 150 premieres lignes de texte sont figees.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, si un document reste en erreur reseau, ou si un gel manque.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import urllib.error
from datetime import datetime, timezone

from scripts import measure_communiques_6k as r450

ROOT = r450.ROOT
RAW = ROOT / "communiques-6k-sujet-brut.json"
OUT = ROOT / "communiques-6k-sujet.json"
OUT_C = ROOT / "communiques-6k-sujet-c.json"

WITNESS_CAP = 20
MAX_LINES = 150
LINE_CHARS = 300
COVER_ZONE = 80
SUBJECT_CAP = r450.SUBJECT_CAP

D1_SHARE = 0.80
D1_MIN_ISSUERS = 3
D2_SAMPLE = 3
D2_SHARE = 0.90
D2C_RANKS = (3, 4, 5)  # §8 : rangs 4 a 6, pas ceux qui ont dicte les amendements

BLOCKS = ["p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "title",
          "center", "document", "type", "sequence", "filename", "description", "text"]

_EXHIBIT = r"(?:EX(?:HIBIT)?[- ]?99(?:\.\d+)?)"
EXHIBIT_LINE = re.compile(rf"^{_EXHIBIT}[.:]?$", re.I)
EXHIBIT_PREFIX = re.compile(rf"^{_EXHIBIT}[.:]?\s+", re.I)
NOTICE_TO = re.compile(r"^Notice to\b", re.I)
YES_NO = re.compile(r"^(Yes|No)\b\W*$", re.I)
SENTENCE_END = re.compile(r"\. (?=[A-Z])")

# §8 (R45-0c)
NOTICE_PREFIX = re.compile(r"^(?i:Notice to) [A-Z]{2,5}(?:/[A-Z]{2,5})?\s+")
IF_YES = re.compile(r"^If [\"“]Yes[\"”] is marked", re.I)
SIGNATURE_STOP = re.compile(
    r"^(?:SIGNATURES?$|Pursuant to the requirements of the Securities Exchange Act)", re.I)
CONTINUATION = {"and", "or", "of", "for", "to", "in", "on", "with", "at", "by", "from"}
TITLE_END = (".", "!", "?", ":")
_MONTHS = ("January|February|March|April|May|June|July|August|September|October|"
           "November|December")
DATE_TEXT = re.compile(rf"\b(?:\d{{1,2}} (?:{_MONTHS}) \d{{4}}|(?:{_MONTHS}) \d{{1,2}}, \d{{4}})\b")
DANGLING = " ,;:-–—"


# ------------------------------------------------------------------- lecture


def text_lines(body: bytes, document: str) -> list[str]:
    """Le texte du document, une ligne par bloc HTML (§6, « Ce qui est lu »)."""
    text = body.decode("utf-8", "replace")
    if document.lower().endswith((".htm", ".html")):
        soup = r450._soup(text)
        for el in soup.find_all(["script", "style"]):
            el.decompose()
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for el in soup.find_all(["td", "th"]):
            el.insert_after(" ")
        for el in soup.find_all(BLOCKS):
            el.insert_before("\n")
            el.insert_after("\n")
        text = soup.get_text("")
    out = []
    for raw_line in text.split("\n"):
        line = r450._clean(raw_line)
        if line:
            out.append(line[:LINE_CHARS])
        if len(out) >= MAX_LINES:
            break
    return out


def _targets(raw450: dict) -> list[tuple[str, int, dict, dict]]:
    """(symbole, cik, 6-K, ligne du document du sujet) - §6 : suivis entiers, 20 par temoin."""
    out = []
    for sym in r450.PANEL:
        row = raw450["symbols"].get(sym) or {}
        if row.get("_error"):
            continue
        read = [f for f in row["filings"] if "documents" in f]
        if sym not in r450.FOLLOWED:
            read = read[:WITNESS_CAP]
        for f in read:
            rows = [d for d in f["documents"] if d.get("seq")]
            doc = next((d for d in rows if d["type"].upper().startswith("EX-99")), None)
            doc = doc or next((d for d in rows if d["type"].upper() == f["form"].upper()), None)
            if doc is not None:
                out.append((sym, row["cik"], f, doc))
    return out


def fetch(raw450: dict) -> dict:
    headers = {"User-Agent": r450._identity() or "", "Accept-Encoding": "identity"}
    docs: list[dict] = []
    for sym, cik, f, doc in _targets(raw450):
        acc = f["accession_no"]
        url = (f"https://www.sec.gov/Archives/edgar/data/{cik}/"
               f"{acc.replace('-', '')}/{doc['document']}")
        rec = {"symbol": sym, "accession_no": acc, "filing_date": f["filing_date"],
               "form": f["form"], "document": doc["document"], "type": doc["type"],
               "index_description": doc["description"],
               "is_exhibit": doc["type"].upper().startswith("EX-99")}
        t0 = time.perf_counter()
        try:
            body = r450._get(url, headers)
        except urllib.error.HTTPError as exc:
            rec["error"] = f"HTTP {exc.code}"
            docs.append(rec)
            continue
        rec["seconds"] = round(time.perf_counter() - t0, 3)
        rec["bytes"] = len(body)
        rec["lines"] = text_lines(body, doc["document"])
        docs.append(rec)
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "r45_0_read_at": raw450["read_at"], "documents": docs}


# ------------------------------------------------------------------- la regle


def _envelope(line: str, rec: dict) -> bool:
    low = line.lower()
    return (low in {rec["type"].lower(), rec["form"].lower(), rec["document"].lower(),
                    (rec.get("index_description") or "").lower()}
            or line.isdigit())


def _cover_skip(line: str) -> bool:
    return (line.lower().startswith("indicate by check mark") or "Rule 101(b)" in line
            or "Form 20-F" in line or bool(YES_NO.match(line)))


def _shorten(line: str) -> tuple[str, bool]:
    m = SENTENCE_END.search(line)
    if m:
        line = line[:m.start() + 1]
    if len(line) <= SUBJECT_CAP:
        return line, False
    cut = line[:SUBJECT_CAP + 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-"), True


def extract_subject(rec: dict, company: frozenset[str]) -> dict:
    """§6, etapes 1 a 5. Rend le sujet, sa ligne d'origine et la coupe."""
    lines = list(rec.get("lines") or [])
    i = 0
    while i < len(lines) and _envelope(lines[i], rec):  # 1. l'enveloppe
        i += 1
    after_cover = False
    if not rec["is_exhibit"]:  # 2. la page de garde
        last = max((k for k in range(min(COVER_ZONE, len(lines))) if "Form 40-F" in lines[k]),
                   default=None)
        if last is not None:
            i, after_cover = max(i, last + 1), True
    for k in range(i, len(lines)):
        line = lines[k]
        if after_cover and _cover_skip(line):
            continue
        if EXHIBIT_LINE.match(line) or line == "[Reference Translation]":  # 3. les mentions
            continue
        if NOTICE_TO.match(line) and len(line) < 30:
            continue
        line = EXHIBIT_PREFIX.sub("", line)
        if r450.is_telling(line, company):  # 4. la premiere ligne parlante
            subject, truncated = _shorten(line)
            return {"subject": subject, "line_no": k, "truncated": truncated}
    return {"subject": None, "line_no": None, "truncated": False}  # 5.


def _envelope_once(lines: list[str], rec: dict) -> int:
    """§8 etape 1 : au plus une ligne de chaque sorte, dans l'ordre type, rang, fichier,
    description ; la description seulement si une des trois a ete consommee."""
    sorts = [lambda l: l.lower() in {rec["type"].lower(), rec["form"].lower()},
             str.isdigit,
             lambda l: l.lower() == rec["document"].lower()]
    i, consumed = 0, False
    for is_sort in sorts:
        if i < len(lines) and is_sort(lines[i]):
            i, consumed = i + 1, True
    desc = (rec.get("index_description") or "").lower()
    if consumed and desc and i < len(lines) and lines[i].lower() == desc:
        i += 1
    return i


def _only_company(line: str | None, company: frozenset[str]) -> bool:
    words = re.findall(r"[A-Za-z]+", line or "")
    return bool(words) and all(w.upper() in company for w in words)


def _continues(line: str) -> bool:
    first = line.split(" ", 1)[0].lower()
    return line[:1].islower() or line.startswith("&") or first in CONTINUATION


def _cut_before_date(subject: str, company: frozenset[str]) -> str:
    m = DATE_TEXT.search(subject)
    if not m or not subject[m.end():].strip(DANGLING + "."):
        return subject
    cut = subject[:m.start()].rstrip(DANGLING)
    return cut if r450.is_telling(cut, company) else subject


def extract_subject_c(rec: dict, company: frozenset[str]) -> dict:
    """§8, etapes 1 a 9. Rend le sujet, sa ligne d'origine, la coupe, et la raison d'un null."""
    lines = list(rec.get("lines") or [])
    i = _envelope_once(lines, rec)  # 1.
    after_cover = False
    if not rec["is_exhibit"]:  # 2.
        last = max((k for k in range(min(COVER_ZONE, len(lines))) if "Form 40-F" in lines[k]),
                   default=None)
        if last is not None:
            i, after_cover = max(i, last + 1), True
    previous = None
    for k in range(i, len(lines)):
        line = lines[k]
        if SIGNATURE_STOP.match(line):  # 3. l'arret
            return {"subject": None, "line_no": k, "truncated": False, "reason": "signature_reached"}
        if after_cover and _cover_skip(line):
            continue
        if IF_YES.match(line) or "12g3-2(b)" in line:  # 3.
            continue
        if EXHIBIT_LINE.match(line) or line == "[Reference Translation]":  # 4.
            continue
        if NOTICE_TO.match(line) and len(line) < 30:
            continue
        line = NOTICE_PREFIX.sub("", EXHIBIT_PREFIX.sub("", line))
        if not r450.is_telling(line, company):
            previous = line
            continue
        parts = [line]  # 5.
        if _only_company(previous, company):  # 6. vers l'arriere
            parts.insert(0, previous)
        j = k
        for _ in range(2):  # 6. vers l'avant
            if parts[-1].endswith(TITLE_END) or j + 1 >= len(lines) or not _continues(lines[j + 1]):
                break
            j += 1
            parts.append(lines[j])
        subject = _cut_before_date(" ".join(parts), company)  # 7.
        subject, truncated = _shorten(subject)  # 8.
        return {"subject": subject, "line_no": k, "truncated": truncated, "reason": None}
    return {"subject": None, "line_no": None, "truncated": False, "reason": "no_telling_line"}  # 9.


# ------------------------------------------------------------------- analyse


def analyse(raw: dict, raw450: dict, rule: str = "b") -> dict:
    """Regle b (§6) ou c (§8). Le D2 de la regle c porte sur les rangs 4 a 6."""
    extract = extract_subject_c if rule == "c" else extract_subject
    ranks = D2C_RANKS if rule == "c" else tuple(range(D2_SAMPLE))
    names = {s: (r.get("name") if not r.get("_error") else None)
             for s, r in raw450["symbols"].items()}
    per: dict[str, dict] = {}
    sample: list[dict] = []
    replay: list[dict] = []
    doc_secs: list[float] = []
    truncated = 0
    reasons: dict[str, int] = {}
    for rec in raw["documents"]:
        sym = rec["symbol"]
        row = per.setdefault(sym, {"read": 0, "with_subject": 0, "errors": 0, "subjects": []})
        if rec.get("error"):
            row["errors"] += 1
            continue
        doc_secs.append(rec["seconds"])
        got = extract(rec, r450.company_words(names.get(sym)))
        rank = row["read"]
        row["read"] += 1
        row["with_subject"] += got["subject"] is not None
        truncated += got["truncated"]
        if got.get("reason"):
            reasons[got["reason"]] = reasons.get(got["reason"], 0) + 1
        entry = {"filing_date": rec["filing_date"], "accession_no": rec["accession_no"],
                 "exhibit": rec["is_exhibit"], **got}
        row["subjects"].append(entry)
        if rank in ranks:
            sample.append({"symbol": sym, "rank": rank + 1, **entry})
        elif rule == "c" and rank < D2_SAMPLE:
            replay.append({"symbol": sym, "rank": rank + 1, **entry})
    for row in per.values():
        row["D1_share"] = round(row["with_subject"] / row["read"], 3) if row["read"] else None
    followed = {s: per[s] for s in r450.FOLLOWED if s in per}
    passing = [s for s, r in followed.items() if r["D1_share"] is not None and r["D1_share"] >= D1_SHARE]
    in_window = {s: len(raw450["symbols"][s]["filings"]) for s in r450.FOLLOWED
                 if not raw450["symbols"][s].get("_error")}
    biggest = max(in_window, key=in_window.get) if in_window else None
    idx_secs = [f["index_seconds"] for r in raw450["symbols"].values() if not r.get("_error")
                for f in r["filings"] if f.get("index_seconds") is not None]
    med_doc = round(statistics.median(doc_secs), 3) if doc_secs else None
    med_idx = round(statistics.median(idx_secs), 3) if idx_secs else None
    cost = (round(in_window[biggest] * (med_idx + med_doc), 2)
            if biggest and med_doc is not None and med_idx is not None else None)
    return {
        "rule": rule, "read_at": raw["read_at"], "rows": per,
        "null_reasons": reasons,
        "D2_replay_ranks_1_3": replay,
        "D1_by_issuer": {s: f"{r['with_subject']}/{r['read']}" for s, r in per.items()},
        "D1_followed_passing": f"{len(passing)}/{len(r450.FOLLOWED)}",
        "D1_below": sorted(s for s, r in followed.items() if s not in passing),
        "D1_pass": len(passing) >= D1_MIN_ISSUERS,
        "D2_sample": sample,
        "D3_median_document_seconds": med_doc,
        "D3_max_document_seconds": max(doc_secs) if doc_secs else None,
        "D3_median_index_seconds": med_idx,
        "D3_biggest_followed": {"symbol": biggest, "in_window": in_window.get(biggest)},
        "D3_weekly_cost_seconds": cost,
        "D4_truncated": truncated,
        "document_errors": sum(r["errors"] for r in per.values()),
    }


SUMMARY = ("D1_by_issuer", "D1_followed_passing", "D1_below", "D1_pass",
           "D3_median_document_seconds", "D3_max_document_seconds", "D3_median_index_seconds",
           "D3_biggest_followed", "D3_weekly_cost_seconds", "D4_truncated", "document_errors",
           "null_reasons")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--rule", choices=["b", "c"], default="b")
    args = p.parse_args(argv)
    if args.fetch and args.rule == "c":
        sys.stdout.write("R45-0c se rejoue sans reseau (§8) : --rule c refuse --fetch\n")
        return 2
    if not r450.RAW.exists():
        sys.stdout.write("gel de R45-0 absent : " + str(r450.RAW) + "\n")
        return 3
    raw450 = json.loads(r450.RAW.read_text(encoding="utf-8"))
    if args.fetch:
        if not r450._identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        try:
            raw = fetch(raw450)
        except r450.NETWORK_ERRORS as exc:
            sys.stdout.write(f"SEC injoignable ({type(exc).__name__}) : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")), raw450, args.rule)
    (OUT_C if args.rule == "c" else OUT).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

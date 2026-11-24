"""Phase 0 de R45 - les communiques des emetteurs etrangers (6-K).

Protocole : `docs/phase0/communiques-6k.md` (ecrit et pousse avant la
lecture, `d2de8bb`).

    python -m scripts.measure_communiques_6k --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_communiques_6k           # relit le gel, rend C1-C5

Le gel porte, par emetteur, les 6-K de l'index `submissions` sur 365 jours et,
pour les 60 plus recents, la page d'index du depot (tableau des documents) et
le titre et le debut du document du sujet.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, si un titre reste en erreur reseau, ou si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
import warnings
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "communiques-6k-brut.json"
OUT = ROOT / "communiques-6k.json"

FOLLOWED = ["RIO", "NVO", "TTAM", "VOXR"]
WITNESSES = ["BHP", "TM", "ASML", "SHEL", "TSM", "SAP"]
PANEL = FOLLOWED + WITNESSES
FORMS = {"6-K", "6-K/A"}

WINDOW_DAYS = 365
READ_CAP = 60
HEAD_CHARS = 300
SUBJECT_CAP = 200

C1_MIN_FILINGS = 4
C1_MIN_ISSUERS = 3
C2_SHARE = 0.80
C2_ISSUER_FLOOR = 0.50
C3_MAX_SECONDS = 10.0
C4_MAX_BYTES = 30_000

# §3 du protocole, fixe avant la lecture.
GENERIC = frozenset(
    "FORM EXHIBIT DOCUMENT COVER PAGE PRESS RELEASE NEWS ANNOUNCEMENT THE AND FOR "
    "FILE HTML HTM REPORT FOREIGN PRIVATE ISSUER PURSUANT RULE UNDER SECURITIES "
    "EXCHANGE ACT MONTH COMMISSION NUMBER DATED".split()
)
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def _soup(html: str):
    from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
    return BeautifulSoup(html, "lxml")


def company_words(name: str | None) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[A-Z]+", (name or "").upper()) if len(w) >= 3)


def telling_words(text: str | None, company: frozenset[str] = frozenset()) -> list[str]:
    """Les mots qui restent au §3 : trois lettres et plus, sans chiffre, hors liste."""
    words = re.findall(r"[A-Za-z0-9]+", (text or "").upper())
    return [w for w in words
            if len(w) >= 3 and w.isalpha() and w not in GENERIC and w not in company]


def is_telling(text: str | None, company: frozenset[str] = frozenset()) -> bool:
    return len(telling_words(text, company)) >= 2


def index_rows(html: str) -> list[dict]:
    """Le tableau des documents d'une page d'index, tel que publie."""
    soup = _soup(html)
    out = []
    for table in soup.find_all("table", class_="tableFile"):
        if "Document Format" not in (table.get("summary") or ""):
            continue
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) < 5:
                continue
            a = tds[2].find("a")
            href = a.get("href") if a else None
            if href and href.startswith("/ix?doc="):
                href = href[len("/ix?doc="):]
            out.append({"seq": _clean(tds[0].get_text()), "description": _clean(tds[1].get_text()),
                        "document": _clean(tds[2].get_text()).split(" ")[0],
                        "type": _clean(tds[3].get_text()), "size": _clean(tds[4].get_text()),
                        "href": href})
    return out


def subject_row(rows: list[dict], form: str) -> dict | None:
    """§2 : la premiere piece EX-99*, sinon le document principal."""
    for r in rows:
        if r["type"].upper().startswith("EX-99") and r["href"]:
            return r
    for r in rows:
        if r["type"].upper() == form.upper() and r["href"]:
            return r
    return None


def _get(url: str, headers: dict) -> bytes:
    time.sleep(0.12)
    last: Exception | None = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except NETWORK_ERRORS as exc:  # le DNS du poste tombe par moments (doctrine)
            last = exc
            time.sleep(2)
    raise last  # type: ignore[misc]


def _fetch_one(sym: str, cik: int, since: date, headers: dict) -> dict:
    t0 = time.perf_counter()
    subs = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers))
    row: dict = {"cik": cik, "name": subs.get("name"),
                 "submissions_seconds": round(time.perf_counter() - t0, 3)}
    recent = subs["filings"]["recent"]
    dates = recent["filingDate"]
    row["recent_oldest"] = min(dates) if dates else None
    row["recent_covers_window"] = bool(dates) and min(dates) <= since.isoformat()
    filings = []
    for i, form in enumerate(recent["form"]):
        if form in FORMS and dates[i] >= since.isoformat():
            filings.append({"form": form, "filing_date": dates[i],
                            "accession_no": recent["accessionNumber"][i],
                            "primary_document": recent["primaryDocument"][i],
                            "primary_doc_description": recent["primaryDocDescription"][i]})
    filings.sort(key=lambda f: (f["filing_date"], f["accession_no"]), reverse=True)
    row["filings"] = filings
    row["not_read"] = max(0, len(filings) - READ_CAP)
    for f in filings[:READ_CAP]:
        acc = f["accession_no"]
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/"
        t0 = time.perf_counter()
        try:
            html = _get(base + f"{acc}-index.htm", headers).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            f["index_error"] = f"HTTP {exc.code}"
            continue
        f["index_seconds"] = round(time.perf_counter() - t0, 3)
        rows = index_rows(html)
        f["documents"] = [{k: v for k, v in r.items() if k != "href"} for r in rows]
        subj = subject_row(rows, f["form"])
        if subj is None:
            f["subject_document"] = None
            continue
        try:
            body = _get("https://www.sec.gov" + subj["href"], headers)
        except urllib.error.HTTPError as exc:
            f["subject_document"] = {"document": subj["document"], "error": f"HTTP {exc.code}"}
            continue
        text = body.decode("utf-8", "replace")
        soup = _soup(text) if subj["document"].lower().endswith((".htm", ".html")) else None
        f["subject_document"] = {
            "document": subj["document"], "type": subj["type"], "bytes": len(body),
            "title": _clean(soup.title.get_text()) if soup and soup.title else None,
            "head": _clean(soup.get_text(" ", strip=True) if soup else text)[:HEAD_CHARS],
        }
    return row


def fetch() -> dict:
    headers = {"User-Agent": _identity() or "", "Accept-Encoding": "identity"}
    tickers = json.loads(_get("https://www.sec.gov/files/company_tickers.json", headers))
    ciks = {v["ticker"].upper(): int(v["cik_str"]) for v in tickers.values()}
    since = date.today() - timedelta(days=WINDOW_DAYS)
    rows: dict[str, dict] = {}
    for sym in PANEL:
        if sym not in ciks:
            rows[sym] = {"_error": "not_in_company_tickers"}
        else:
            try:
                rows[sym] = _fetch_one(sym, ciks[sym], since, headers)
            except NETWORK_ERRORS as exc:
                rows[sym] = {"_error": f"network: {type(exc).__name__}: {exc}"[:300]}
        sys.stdout.write(f"{sym} {'erreur' if rows[sym].get('_error') else len(rows[sym]['filings'])}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "window_start": since.isoformat(), "symbols": rows}


# ------------------------------------------------------------------- analyse


def _index_subject(f: dict, company: frozenset[str]) -> str | None:
    """Le sujet lu dans l'index : la description principale, sinon celle d'une piece."""
    if is_telling(f.get("primary_doc_description"), company):
        return f["primary_doc_description"]
    for d in f.get("documents") or []:
        # Gel du 2026-11-24 : chaque page d'index finit par une ligne sans
        # `Seq`, « Complete submission text file », ecrite par EDGAR et non par
        # l'emetteur (§3). Comptee, elle rendait C2 a 303/303 a elle seule.
        if not d.get("seq"):
            continue
        if is_telling(d.get("description"), company):
            return d["description"]
    return None


def _document_subject(f: dict, company: frozenset[str]) -> str | None:
    doc = f.get("subject_document") or {}
    for k in ("title", "head"):
        if is_telling(doc.get(k), company):
            return doc[k]
    return None


def _block(row: dict, company: frozenset[str]) -> list[dict]:
    """§4 C4 : ce qu'une route ajouterait, sur toute la fenetre."""
    out = []
    for f in row["filings"]:
        acc = f["accession_no"]
        subj = _index_subject(f, company)
        out.append({"form": f["form"], "filing_date": f["filing_date"], "accession_no": acc,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                           f"{acc.replace('-', '')}/{acc}-index.htm",
                    "subject": subj[:SUBJECT_CAP] if subj else None})
    return out


def analyse(raw: dict) -> dict:
    rows: dict[str, dict] = {}
    all_read = all_index = all_doc = all_win = all_primary = 0
    index_secs: list[float] = []
    for sym, row in raw["symbols"].items():
        if row.get("_error"):
            rows[sym] = {"error": row["_error"]}
            continue
        company = company_words(row.get("name"))
        filings = row["filings"]
        read = [f for f in filings if "documents" in f]
        idx = [f for f in read if _index_subject(f, company)]
        doc = [f for f in read if _index_subject(f, company) or _document_subject(f, company)]
        primary = [f for f in filings if is_telling(f.get("primary_doc_description"), company)]
        index_secs += [f["index_seconds"] for f in read if f.get("index_seconds") is not None]
        all_read += len(read)
        all_index += len(idx)
        all_doc += len(doc)
        all_win += len(filings)
        all_primary += len(primary)
        rows[sym] = {
            "name": row.get("name"), "in_window": len(filings), "read": len(read),
            "not_read": row.get("not_read"), "recent_covers_window": row.get("recent_covers_window"),
            "index_errors": sum(1 for f in filings if f.get("index_error")),
            "C2_index_subject": f"{len(idx)}/{len(read)}",
            "C2_share": round(len(idx) / len(read), 3) if read else None,
            "C2a_primary_description": f"{len(primary)}/{len(filings)}",
            "C2b_index_or_document": f"{len(doc)}/{len(read)}",
            "primary_descriptions_seen": sorted({(f.get("primary_doc_description") or "")
                                                for f in filings})[:15],
            "block_bytes": len(json.dumps(_block(row, company), separators=(",", ":"),
                                          ensure_ascii=False).encode("utf-8")),
        }
        if sym in FOLLOWED:
            rows[sym]["C5_subjects"] = [
                {"filing_date": f["filing_date"], "subject": _index_subject(f, company),
                 "document_subject": None if _index_subject(f, company) else _document_subject(f, company)}
                for f in read]

    ok_followed = {s: rows[s] for s in FOLLOWED if s in rows and "error" not in rows[s]}
    depositing = [s for s, r in ok_followed.items() if r["in_window"] >= C1_MIN_FILINGS]
    median_idx = round(statistics.median(index_secs), 3) if index_secs else None
    biggest = max(ok_followed.items(), key=lambda kv: kv[1]["in_window"], default=(None, {}))
    heaviest = max(ok_followed.items(), key=lambda kv: kv[1]["block_bytes"], default=(None, {}))
    heaviest_all = max(((s, r) for s, r in rows.items() if "error" not in r),
                       key=lambda kv: kv[1]["block_bytes"], default=(None, {}))
    c2_share = all_index / all_read if all_read else None
    c3_cost = (median_idx * biggest[1]["in_window"]) if median_idx is not None and biggest[0] else None
    return {
        "read_at": raw["read_at"], "window_start": raw["window_start"], "rows": rows,
        "C1_depositing": f"{len(depositing)}/{len(FOLLOWED)}",
        "C1_pass": len(depositing) >= C1_MIN_ISSUERS,
        "C1_counts": {s: r["in_window"] for s, r in ok_followed.items()},
        "C2_index_subject": f"{all_index}/{all_read}",
        "C2_pass": c2_share is not None and c2_share >= C2_SHARE,
        "C2_below_floor": sorted(s for s, r in rows.items()
                                 if r.get("C2_share") is not None and r["C2_share"] < C2_ISSUER_FLOOR),
        "C2a_primary_description": f"{all_primary}/{all_win}",
        "C2a_one_read_suffices": bool(all_win) and all_primary / all_win >= C2_SHARE,
        "C2b_index_or_document": f"{all_doc}/{all_read}",
        "C3_median_index_seconds": median_idx,
        "C3_biggest_followed": {"symbol": biggest[0], "in_window": biggest[1].get("in_window")},
        "C3_cost_seconds": round(c3_cost, 2) if c3_cost is not None else None,
        "C3_synchronous": c3_cost is not None and c3_cost <= C3_MAX_SECONDS,
        "C4_heaviest_followed": {"symbol": heaviest[0], "bytes": heaviest[1].get("block_bytes")},
        "C4_pass": heaviest[0] is not None and heaviest[1]["block_bytes"] < C4_MAX_BYTES,
        "C4_heaviest_panel": {"symbol": heaviest_all[0], "bytes": heaviest_all[1].get("block_bytes")},
    }


SUMMARY = ("C1_depositing", "C1_pass", "C1_counts", "C2_index_subject", "C2_pass", "C2_below_floor",
           "C2a_primary_description", "C2a_one_read_suffices", "C2b_index_or_document",
           "C3_median_index_seconds", "C3_biggest_followed", "C3_cost_seconds", "C3_synchronous",
           "C4_heaviest_followed", "C4_pass", "C4_heaviest_panel")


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

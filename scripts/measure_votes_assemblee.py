"""Phase 0 de R43 - les resultats de vote en assemblee (8-K, item 5.07).

Protocole : `docs/phase0/votes-assemblee.md` (ecrit et pousse avant la
lecture, `fcfb840`).

    python -m scripts.measure_votes_assemblee --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_votes_assemblee           # relit le gel, rend C1-C6

Le gel porte, par titre, les 8-K 5.07 de l'index sur 24 mois et, pour le plus
recent, le texte de l'item et chaque tableau du document, cellule par cellule.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, ou si aucun titre n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import statistics
import sys
import time
import warnings
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "votes-assemblee-brut.json"
OUT = ROOT / "votes-assemblee.json"

FOLLOWED_US = ["EOG", "CRWD", "TMDX", "RS", "MPWR", "KEX", "ARDX"]
FOREIGN = ["TTAM", "RIO", "NVO", "VOXR"]
WITNESSES = ["AAPL", "JNJ", "PSX", "DIS"]
PANEL = FOLLOWED_US + FOREIGN + WITNESSES
US = FOLLOWED_US + WITNESSES
# La derniere assemblee de PSX (2026) n'etait pas disputee : son role de temoin
# se joue sur celle de 2025 (Elliott, deux listes), lue en plus et hors des
# denominateurs. Ajoute apres le premier gel, dit au §5.
CONTESTED = {"PSX": "0001193125-25-129526"}

INDEX_MONTHS = 24
ITEM_TEXT_CAP = 6000

C1_MAX_AGE_DAYS = 400
C1_MIN = 9
C2_MIN = 9
C3_COMPLETE_SHARE = 0.95
C3B_LABEL_SHARE = 0.90
C4_MAX_BYTES = 20_000
C5_MAX_SECONDS = 10.0

NULL_CELLS = {"-", "—", "–", "n/a", "na", "*", "?", "​"}
NUMBER = re.compile(r"^\(?\$?\s*([\d,]+(?:\.\d+)?)\s*\)?$")
PERCENT = re.compile(r"^([\d.]+)\s*%$")
LABEL_HEADER = re.compile(r"nominee|director|proposal|name|matter", re.I)
# Un compte de voix : 1 000 et plus groupe par virgules, ou cinq chiffres nus (C3c).
VOTE_COUNT = re.compile(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{5,}\b")


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def _soup(html: str):
    from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
    return BeautifulSoup(html, "lxml")


def tables_of(html: str) -> list[list[list[str]]]:
    """Chaque tableau, ligne par ligne, cellules non vides, texte nettoye."""
    out = []
    for t in _soup(html).find_all("table"):
        rows = []
        for tr in t.find_all("tr"):
            cells = [_clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
            cells = [c for c in cells if c]
            if cells:
                rows.append(cells)
        if rows:
            out.append(rows)
    return out


def item_text(html: str) -> str | None:
    """De « 5.07 » a l'item suivant ou a la signature ; None si l'item n'y est pas."""
    text = _clean(_soup(html).get_text(" ", strip=True))
    # Premier gel du 2026-11-24, KEX : le premier « 5.07 » du document est un
    # renvoi de l'item 5.02 (« 5.07 of this Current Report ») ; l'item lui-meme
    # s'ouvre sur son intitule.
    heads = [m.start() for m in re.finditer(r"5\.07\W{0,6}Submission", text, re.I)]
    i = heads[0] if heads else text.find("5.07")
    if i < 0:
        return None
    rest = text[i:]
    ends = [m.start() for m in re.finditer(r"Item\s+(?:[1-9]\.\d{2})|SIGNATURES?\b", rest[4:], re.I)]
    return rest[: ends[0] + 4] if ends else rest


def _fetch_one(sym: str, since: date) -> dict:
    from edgar import Company

    company = Company(sym)
    row: dict = {"cik": str(company.cik)}
    filings = company.get_filings(form=["8-K", "8-K/A"], amendments=True)
    entries = list(filings) if filings is not None else []
    row["eight_k_count"] = len(entries)
    hits = [f for f in entries
            if "5.07" in (getattr(f, "items", "") or "") and f.filing_date >= since]
    row["item_507"] = [{"form": f.form, "filing_date": str(f.filing_date),
                        "accession_no": f.accession_no, "items": f.items} for f in hits]
    if not hits:
        row["latest"] = None
        return row
    row["latest"] = _read(company, sym, max(hits, key=lambda f: (f.filing_date, f.accession_no)))
    if sym in CONTESTED:
        e = next((f for f in hits if f.accession_no == CONTESTED[sym]), None)
        row["contested"] = _read(company, sym, e) if e else {"error": "not_in_index"}
    return row


def _read(company, sym: str, e) -> dict:
    from edgar import Filing

    t0 = time.perf_counter()
    # Releve en ouvrant EOG : `Filing.html()` leve, la page d'index ne donne a
    # edgartools 5.49 aucun document principal. La piece du formulaire se lit.
    filing = Filing(cik=company.cik, company=sym, form=e.form,
                    filing_date=str(e.filing_date), accession_no=e.accession_no)
    main = [a for a in filing.attachments if (a.document_type or "") == e.form]
    if not main:
        return {"accession_no": e.accession_no, "error": "no_primary_attachment"}
    html = main[0].download()
    if isinstance(html, bytes):
        html = html.decode("utf-8", "replace")
    seconds = round(time.perf_counter() - t0, 2)
    text = item_text(html)
    return {
        "form": e.form, "filing_date": str(e.filing_date), "accession_no": e.accession_no,
        "document": main[0].document, "url": f"https://www.sec.gov/Archives/edgar/data/"
        f"{company.cik}/{e.accession_no.replace('-', '')}/{main[0].document}",
        "seconds": seconds, "document_chars": len(html),
        "item_text": text[:ITEM_TEXT_CAP] if text else None,
        "item_text_chars": len(text) if text else 0,
        "tables": tables_of(html),
    }


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair (releve a R34-1a).
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(_identity())
    since = date.today() - timedelta(days=INDEX_MONTHS * 31)
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            rows[sym] = _fetch_one(sym, since)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"[:500]}
        sys.stdout.write(f"{sym} {'erreur' if rows[sym].get('_error') else 'lu'}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


# ------------------------------------------------------------------- analyse


def _kind(header_cell: str) -> str | None:
    h = header_cell.lower()
    if "withh" in h:
        return "withheld"
    if "against" in h:
        return "against"
    if "abstain" in h or "abstention" in h:
        return "abstain"
    if "broker" in h or "non-vote" in h:
        return "broker_non_votes"
    if "%" in h or "percent" in h:
        return "pct_published"
    # Gel du 2026-11-24, RS : l'en-tete du libelle est « Nominee for director ».
    # Lu comme une colonne `for`, il decalait les neuf lignes d'un cran (C3
    # rendu 89/98 sous l'analyseur pousse avec le protocole, §5).
    if LABEL_HEADER.search(h):
        return None
    if re.search(r"\bfor\b", h):
        return "for"
    return None


def _value(cell: str):
    """('n', int|float) pour un nombre, ('p', float) pour un pourcentage, ('null', None)."""
    c = cell.strip()
    if c.lower() in NULL_CELLS or not c:
        return ("null", None)
    m = PERCENT.match(c)
    if m:
        return ("p", float(m.group(1)))
    m = NUMBER.match(c)
    if m:
        s = m.group(1).replace(",", "")
        return ("n", float(s) if "." in s else int(s))
    return None


def _merge_percent_signs(cells: list[str]) -> list[str]:
    """`99.42` puis `%` dans deux cellules -> `99.42%`."""
    out: list[str] = []
    for c in cells:
        if c == "%" and out:
            out[-1] = out[-1] + "%"
        else:
            out.append(c)
    return out


def _is_frequency(header: list[str]) -> bool:
    # Premier gel du 2026-11-24, ARDX : « One Year Two Years Three Years ».
    joined = " ".join(header).lower()
    return bool(re.search(r"\b(?:1|one)\s*year", joined) and re.search(r"\b(?:3|three)\s*years", joined))


def _transposed(table: list[list[str]]) -> dict | None:
    """Premier gel du 2026-11-24, KEX : une ligne par sorte de voix, « For | 49,138,056 ».

    Hors du §3 tel qu'ecrit (aucune ligne d'en-tete), ajoute apres la lecture
    et dit au §5 : quatre resolutions sur cinq de KEX sont ecrites ainsi.
    """
    res: dict = {"label": None, "aligned": True, "for": None, "against": None, "withheld": None,
                 "abstain": None, "broker_non_votes": None, "pct_published": None}
    seen = 0
    for r in table:
        if len(r) != 2 or _kind(r[0]) is None or _value(r[1]) is None:
            return None
        v = _value(r[1])
        if v[0] == "n":
            res[_kind(r[0])] = v[1]
        seen += 1
    if seen < 2 or res["for"] is None:
        return None
    return {"kind": "votes", "columns": ["transposed"], "results": [res]}


def vote_results(table: list[list[str]]) -> dict | None:
    """Lecture du §3 ; None si le tableau n'est pas un tableau de votes."""
    flipped = _transposed(table)
    if flipped:
        return flipped
    head_i = None
    for i, r in enumerate(table):
        kinds = {_kind(c) for c in r}
        if _is_frequency(r) or ("for" in kinds and ({"against", "withheld"} & kinds)):
            head_i = i
            break
    if head_i is None:
        return None
    header = table[head_i]
    if _is_frequency(header):
        return {"kind": "frequency", "header": header,
                "rows": [r for r in table[head_i + 1:] if any(_value(c) for c in r)]}
    cols = [k for k in (_kind(c) for c in header) if k]
    results = []
    for r in table[head_i + 1:]:
        cells = _merge_percent_signs(r)
        label_cells = [c for c in cells if _value(c) is None]
        values = [_value(c) for c in cells if _value(c) is not None]
        if not any(v[0] in ("n", "p") for v in values):
            continue
        res: dict = {"label": " ".join(label_cells) or None, "aligned": len(values) == len(cols)}
        for k in ("for", "against", "withheld", "abstain", "broker_non_votes", "pct_published"):
            res[k] = None
        if res["aligned"]:
            for k, v in zip(cols, values):
                if k == "pct_published":
                    res[k] = v[1]
                elif v[0] == "n":
                    res[k] = v[1]
        results.append(res)
    return {"kind": "votes", "columns": cols, "results": results}


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _complete(r: dict) -> bool:
    return isinstance(r["for"], int) and (isinstance(r["against"], int) or isinstance(r["withheld"], int))


def _block(latest: dict, parsed: list[dict]) -> dict:
    """Le bloc que la route ajouterait, pour C4."""
    return {"filing_date": latest["filing_date"], "accession_no": latest["accession_no"],
            "url": latest["url"],
            "results": [{k: v for k, v in r.items() if k != "aligned"}
                        for p in parsed if p["kind"] == "votes" for r in p["results"]],
            "frequency": [p["rows"] for p in parsed if p["kind"] == "frequency"]}


def _contested(doc: dict | None) -> dict | None:
    if not doc or doc.get("error"):
        return None if not doc else {"error": doc["error"]}
    res = [r for p in (vote_results(t) for t in doc["tables"]) if p and p["kind"] == "votes"
           for r in p["results"]]
    return {"filing_date": doc["filing_date"], "results": len(res),
            "complete": sum(1 for r in res if _complete(r)),
            "labelled": [r["label"] for r in res if r["label"]],
            "unaligned": sum(1 for r in res if not r["aligned"])}


def analyse(raw: dict) -> dict:
    read_on = date.fromisoformat(raw["read_at"][:10])
    rows: dict[str, dict] = {}
    for sym, row in raw["symbols"].items():
        if row.get("_error"):
            rows[sym] = {"error": row["_error"]}
            continue
        latest = row.get("latest")
        out = {"eight_k_count": row.get("eight_k_count"), "item_507_filings": len(row.get("item_507") or []),
               "latest": None if not latest else latest.get("filing_date"),
               "age_days": None, "vote_tables": 0, "frequency_tables": 0, "results": 0,
               "complete": 0, "labelled": 0, "unaligned": 0, "seconds": None, "block_bytes": 0}
        if latest and not latest.get("error"):
            parsed = [p for p in (vote_results(t) for t in latest["tables"]) if p]
            res = [r for p in parsed if p["kind"] == "votes" for r in p["results"]]
            in_tables = {_digits(c) for t in latest["tables"] if vote_results(t)
                         for r in t for c in r}
            prose = [m.group(0) for m in VOTE_COUNT.finditer(latest["item_text"] or "")
                     if _digits(m.group(0)) not in in_tables]
            out.update({
                "counts_outside_vote_tables": prose,
                "age_days": (read_on - date.fromisoformat(latest["filing_date"])).days,
                "vote_tables": sum(1 for p in parsed if p["kind"] == "votes"),
                "frequency_tables": sum(1 for p in parsed if p["kind"] == "frequency"),
                "results": len(res),
                "complete": sum(1 for r in res if _complete(r)),
                "labelled": sum(1 for r in res if r["label"]),
                "unaligned": sum(1 for r in res if not r["aligned"]),
                "columns_seen": sorted({c for p in parsed if p["kind"] == "votes" for c in p["columns"]}),
                "seconds": latest["seconds"],
                "item_text_chars": latest["item_text_chars"],
                "block_bytes": len(json.dumps(_block(latest, parsed), separators=(",", ":"),
                                              ensure_ascii=False).encode("utf-8")),
            })
        elif latest:
            out["error"] = latest["error"]
        rows[sym] = out

    us = {s: rows[s] for s in US if s in rows and "error" not in rows[s]}
    fresh = [s for s, r in us.items() if r["age_days"] is not None and r["age_days"] < C1_MAX_AGE_DAYS]
    with_filing = [s for s, r in us.items() if r["latest"]]
    tabled = [s for s in with_filing if us[s]["vote_tables"]]
    n_res = sum(r["results"] for r in us.values())
    n_complete = sum(r["complete"] for r in us.values())
    n_label = sum(r["labelled"] for r in us.values())
    secs = [r["seconds"] for r in us.values() if r["seconds"] is not None]
    median_s = round(statistics.median(secs), 2) if secs else None
    worst = max(rows.items(), key=lambda kv: kv[1].get("block_bytes", 0))
    return {
        "read_at": raw["read_at"],
        "rows": rows,
        "C1_fresh": f"{len(fresh)}/{len(us)}",
        "C1_pass": len(fresh) >= C1_MIN,
        "C1_missing": sorted(set(us) - set(fresh)),
        "C2_tabled": f"{len(tabled)}/{len(with_filing)}",
        "C2_pass": len(tabled) >= C2_MIN,
        "C2_untabled": sorted(set(with_filing) - set(tabled)),
        "C3_complete": f"{n_complete}/{n_res}",
        "C3_pass": bool(n_res) and n_complete / n_res >= C3_COMPLETE_SHARE,
        "C3_incomplete_by_symbol": {s: r["results"] - r["complete"] for s, r in us.items()
                                    if r["results"] - r["complete"]},
        "C3c_counts_outside_vote_tables": {s: len(r.get("counts_outside_vote_tables", []))
                                           for s, r in us.items()},
        "C3b_labelled": f"{n_label}/{n_res}",
        "C3b_label_from_text_needed": bool(n_res) and n_label / n_res < C3B_LABEL_SHARE,
        "C4_worst": {"symbol": worst[0], "bytes": worst[1].get("block_bytes", 0)},
        "C4_pass": worst[1].get("block_bytes", 0) < C4_MAX_BYTES,
        "C5_median_seconds": median_s,
        "C5_max_seconds": max(secs) if secs else None,
        "C5_synchronous": median_s is not None and median_s <= C5_MAX_SECONDS,
        "contested_witness": {s: _contested(raw["symbols"].get(s, {}).get("contested"))
                              for s in CONTESTED},
        "C6_foreign": {s: rows.get(s, {}).get("item_507_filings") for s in FOREIGN},
        "C6_pass": all(rows.get(s, {}).get("item_507_filings") == 0 for s in FOREIGN),
    }


SUMMARY = ("C1_fresh", "C1_pass", "C1_missing", "C2_tabled", "C2_pass", "C2_untabled",
           "C3_complete", "C3_pass", "C3_incomplete_by_symbol", "C3c_counts_outside_vote_tables", "C3b_labelled",
           "C3b_label_from_text_needed", "C4_worst", "C4_pass", "C5_median_seconds",
           "C5_max_seconds", "C5_synchronous", "contested_witness", "C6_foreign", "C6_pass")


HTML_FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "meeting_votes" / "documents.json.gz"


def freeze_html(raw: dict) -> dict:
    """R43-1 : les documents du gel, en HTML, pour les tests de la route.

    Relit chaque document par l'adresse que la ROUTE construira (CIK, accession,
    `primaryDocument` de l'index `submissions`), pas par la piece d'edgartools :
    le test porte ainsi aussi sur le choix du document.
    """
    import urllib.request

    headers = {"User-Agent": _identity() or "", "Accept-Encoding": "identity"}

    def get(url: str) -> bytes:
        time.sleep(0.2)
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
            return r.read()

    docs: dict[str, dict] = {}
    for sym, row in raw["symbols"].items():
        for key in ("latest", "contested"):
            doc = row.get(key)
            if not doc or doc.get("error"):
                continue
            subs = json.loads(get(f"https://data.sec.gov/submissions/CIK{int(row['cik']):010d}.json"))
            recent = subs["filings"]["recent"]
            i = recent["accessionNumber"].index(doc["accession_no"]) if doc["accession_no"] in recent["accessionNumber"] else None
            primary = recent["primaryDocument"][i] if i is not None else None
            name = primary or doc["document"]
            url = (f"https://www.sec.gov/Archives/edgar/data/{int(row['cik'])}/"
                   f"{doc['accession_no'].replace('-', '')}/{name}")
            docs[f"{sym}:{key}"] = {
                "symbol": sym, "cik": int(row["cik"]), "form": doc["form"],
                "filing_date": doc["filing_date"], "accession_no": doc["accession_no"],
                "items": recent["items"][i] if i is not None else None,
                "primary_document": primary, "attachment_document": doc["document"],
                "url": url, "html": get(url).decode("utf-8", "replace"),
            }
            sys.stdout.write(f"{sym} {key} {name} {'=' if primary == doc['document'] else '!='}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "documents": docs}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--freeze-html", action="store_true",
                   help="R43-1 : fige les documents du gel en HTML pour les tests")
    args = p.parse_args(argv)
    if args.freeze_html:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        if not RAW.exists():
            sys.stdout.write("gel absent : " + str(RAW) + "\n")
            return 3
        import gzip

        try:
            frozen = freeze_html(json.loads(RAW.read_text(encoding="utf-8")))
        except OSError as exc:
            sys.stdout.write(f"SEC injoignable ({type(exc).__name__}) : rien d'ecrit\n")
            return 3
        HTML_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(HTML_FIXTURE, "wt", encoding="utf-8") as fh:
            json.dump(frozen, fh, ensure_ascii=False)
        return 0
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") for r in raw["symbols"].values()):
            sys.stdout.write("SEC muette sur tout le panel : rien d'ecrit\n")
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

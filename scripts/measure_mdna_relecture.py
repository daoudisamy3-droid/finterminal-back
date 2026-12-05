"""Phase 0 de D92 - un MD&A lisible a la SEC sort par moments illisible.

Question : quand une lecture du MD&A echoue, est-ce la PAGE qui n'est pas
venue (la soumission `.txt` refusee ou vide, edgartools se rabat alors sur la
page d'index) ou la SECTION qu'edgartools ne decoupe pas ? Et une page non
venue peut-elle produire `mdna_not_extracted`, raison cachee 30 jours ?

Panel (regle) : les 7 titres domestiques de 13-1, leurs 3 rapports les plus
recents du gel `resultats-texte-brut.json`, plus les 3 accessions de D92 ; la
reference est le resultat de 13-1 (MD&A extrait ou `none`).

Chaque document est lu PASSES fois, une passe apres l'autre (relectures
espacees de la duree d'une passe), chaque fois sur un `Filing` neuf et avec le
cache disque d'edgartools COUPE : sinon la premiere lecture reussie se sert
pour toujours depuis le disque et l'intermittence ne se voit plus.

Une lecture note : l'origine de la soumission (`txt` si l'en-tete SGML est
lu, `homepage` si edgartools s'est rabattu sur la page d'index), la page
principale (caracteres ou classe d'erreur), et l'issue selon la regle servie
(`_fetch_earnings_document_sync`) : `text` et ses caracteres, `none` (servi
`mdna_not_extracted`, cache), `error:<classe>` (servi `document_unreadable`).

Criteres fixes avant la lecture :
- C1 : toute lecture dont l'issue differe de la reference de 13-1 a une
  origine `homepage` ou une page principale absente -> la cause se detecte
  AVANT le decoupage ;
- C2 : nombre de lectures `homepage` dont l'issue est `none` ou sous
  `MDNA_MIN_CHARS` (donc cachee 30 jours) ; > 0 prouve le defaut ;
- C3 : les documents `none` en 13-1 sortent `none` a chaque lecture `txt`
  (la section non decoupee est stable).

    python -m scripts.measure_mdna_relecture --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_mdna_relecture           # rejoue C1-C3 sur le gel

Sortie 3 sans rien ecrire si `SEC_EDGAR_USER_AGENT` manque ou si le premier
document reste en erreur reseau.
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
from typing import Any

ROOT = Path(__file__).resolve().parent.parent / "docs" / "phase0"
SOURCE = ROOT / "resultats-texte-brut.json"
RAW = ROOT / "mdna-relecture-brut.json"
OUT = ROOT / "mdna-relecture.json"

CIKS = {"EOG": 821189, "TMDX": 1756262, "TTAN": 1638826, "RS": 861884,
        "MPWR": 1280452, "KEX": 56047, "ARDX": 1437402}
PER_SYMBOL = 3
D92_ACCESSIONS = ("0001193125-26-449827", "0001638826-26-000028", "0001638826-26-000094")
PASSES = 3

NETWORK_ERRORS = (
    "ConnectError", "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout",
    "ReadError", "WriteError", "RemoteProtocolError", "NetworkError", "TimeoutException",
    "ConnectionError", "TimeoutError", "OSError", "gaierror",
)


def panel(source: dict) -> list[dict]:
    rows = [r for r in source["documents"] if r["form"] in ("10-Q", "10-K") and r["symbol"] in CIKS]
    out: list[dict] = []
    for sym in CIKS:
        mine = sorted((r for r in rows if r["symbol"] == sym), key=lambda r: r["filingDate"], reverse=True)
        keep = mine[:PER_SYMBOL] + [r for r in mine[PER_SYMBOL:] if r["accessionNumber"] in D92_ACCESSIONS]
        for r in keep:
            out.append({
                "symbol": sym, "cik": CIKS[sym], "form": r["form"], "filing_date": r["filingDate"],
                "accession_number": r["accessionNumber"],
                "reference_chars": (r.get("mdna") or {}).get("chars"),
            })
    return out


class _Warnings(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage()[:200])


def read_one(doc: dict) -> dict:
    from edgar import Filing

    handler = _Warnings()
    logging.getLogger("edgar").addHandler(handler)
    t0 = time.perf_counter()
    row: dict[str, Any] = {"origin": None, "html_chars": None, "outcome": None, "chars": None}
    try:
        filing = Filing(cik=doc["cik"], company=doc["symbol"], form=doc["form"],
                        filing_date=doc["filing_date"], accession_no=doc["accession_number"])
        try:
            sgml = filing.sgml()
            row["origin"] = "txt" if sgml.header.text else "homepage"
        except Exception as e:  # noqa: BLE001 - nommee dans le gel
            row["origin"] = f"error:{type(e).__name__}"
        try:
            html = filing.html()
            row["html_chars"] = len(html) if html is not None else "none"
        except Exception as e:  # noqa: BLE001
            row["html_chars"] = f"error:{type(e).__name__}"
        # La regle servie, sur un Filing NEUF : ce que la route aurait rendu.
        filing2 = Filing(cik=doc["cik"], company=doc["symbol"], form=doc["form"],
                         filing_date=doc["filing_date"], accession_no=doc["accession_number"])
        try:
            sgml2 = filing2.sgml()
            row["served_origin"] = "txt" if sgml2.header.text else "homepage"
            obj = filing2.obj()
            if doc["form"] == "10-Q":
                try:
                    text = obj["Part I, Item 2"]
                except KeyError:
                    text = None
            else:
                text = obj.management_discussion
            row["outcome"] = "text" if text else "none"
            row["chars"] = len(text) if text is not None else None
        except Exception as e:  # noqa: BLE001
            row["outcome"] = f"error:{type(e).__name__}"
    finally:
        logging.getLogger("edgar").removeHandler(handler)
    row["seconds"] = round(time.perf_counter() - t0, 1)
    row["edgar_warnings"] = handler.messages
    return row


def _is_network(row: dict) -> bool:
    return any(str(v).startswith("error:") and str(v)[6:] in NETWORK_ERRORS
               for v in (row.get("origin"), row.get("html_chars"), row.get("outcome")))


def fetch() -> int:
    agent = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent\n")
        return 3
    import edgar.httpclient as hc
    from edgar import set_identity

    set_identity(agent)
    hc.HTTP_MGR = hc.get_http_mgr(cache_enabled=False, request_per_sec_limit=hc.get_edgar_rate_limit_per_sec())

    docs = panel(json.loads(SOURCE.read_text(encoding="utf-8")))
    first = read_one(docs[0])
    if _is_network(first):
        sys.stdout.write("premier document en erreur reseau : rien d'ecrit\n")
        return 3
    reads: list[dict] = []
    for p in range(1, PASSES + 1):
        for i, doc in enumerate(docs):
            row = first if (p == 1 and i == 0) else read_one(doc)
            row.update({"pass": p, "accession_number": doc["accession_number"],
                        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            reads.append(row)
            sys.stdout.write(f"{p} {doc['symbol']} {doc['accession_number']} {row['origin']} "
                             f"{row['html_chars']} {row['outcome']} {row['chars']} {row['seconds']}\n")
            sys.stdout.flush()
    RAW.write_text(json.dumps({"edgartools": __import__("edgar").__version__, "cache": "disabled",
                               "passes": PASSES, "documents": docs, "reads": reads},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def judge(raw: dict) -> dict:
    from app.services.earnings_documents import MDNA_MIN_CHARS

    docs = {d["accession_number"]: d for d in raw["documents"]}

    def served(row: dict) -> str:
        if row["outcome"] == "text" and (row["chars"] or 0) >= MDNA_MIN_CHARS:
            return "text"
        if row["outcome"] in ("text", "none"):
            return "mdna_not_extracted"
        return "document_unreadable"

    def expected(doc: dict) -> str:
        return "text" if (doc["reference_chars"] or 0) >= MDNA_MIN_CHARS else "mdna_not_extracted"

    reads = raw["reads"]
    differing = [r for r in reads if served(r) != expected(docs[r["accession_number"]])]
    page_missing = [r for r in reads if r.get("served_origin") != "txt"]
    c1 = [r for r in differing if r.get("served_origin") == "txt" and isinstance(r["html_chars"], int)]
    c2 = [r for r in page_missing if served(r) == "mdna_not_extracted"]
    none_docs = [a for a, d in docs.items() if expected(d) == "mdna_not_extracted"]
    c3 = [r for r in reads if r["accession_number"] in none_docs and r.get("served_origin") == "txt"
          and served(r) != "mdna_not_extracted"]
    return {
        "reads": len(reads),
        "documents": len(docs),
        "origin_counts": {o: sum(1 for r in reads if r.get("served_origin") == o)
                          for o in sorted({str(r.get("served_origin")) for r in reads})},
        "differing_from_13_1": [{k: r.get(k) for k in ("pass", "accession_number", "served_origin",
                                                        "html_chars", "outcome", "chars")} for r in differing],
        "C1_differing_with_txt_origin": len(c1),
        "C1": "tenu" if not c1 else "non tenu",
        "C2_homepage_reads": len(page_missing),
        "C2_homepage_cached_as_not_extracted": len(c2),
        "C3_none_docs": len(none_docs),
        "C3_none_docs_read_otherwise_on_txt": len(c3),
        "C3": "tenu" if not c3 else "non tenu",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    if args.fetch:
        code = fetch()
        if code:
            return code
    result = judge(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "differing_from_13_1"}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
